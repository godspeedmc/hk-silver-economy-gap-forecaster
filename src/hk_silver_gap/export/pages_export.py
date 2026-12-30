"""Export compact static JSON payload (`docs/data/latest.json`) for GitHub Pages."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from hk_silver_gap.config import DB_PATH, DOCS_DATA_DIR, load_config
from hk_silver_gap.warehouse.duckdb_runner import query_dataframe


def export_pages_json(
    *,
    db_path: Path | None = None,
    output_path: Path | None = None,
) -> Path:
    """Build docs/data/latest.json for the zero-backend GitHub Pages interactive dashboard."""
    cfg = load_config()
    target_db = db_path or DB_PATH
    out_file = output_path or (DOCS_DATA_DIR / "latest.json")
    out_file.parent.mkdir(parents=True, exist_ok=True)

    districts_df = query_dataframe("SELECT * FROM pbi_dim_district ORDER BY district_code", db_path=target_db)
    gap_df = query_dataframe(
        "SELECT * FROM gold_district_capacity_gap ORDER BY scenario_id, year, gap_rank",
        db_path=target_db,
    )
    tpu_df = query_dataframe(
        "SELECT * FROM gold_tpu_clinic_opportunity ORDER BY site_priority_rank",
        db_path=target_db,
    )
    fac_df = query_dataframe(
        """
        SELECT facility_id, facility_name, facility_type, district_code, ha_cluster,
               lat, lon, daily_quota_slots, annual_quota_visits, evening_weekend_clinic
        FROM silver_facilities_clean
        """,
        db_path=target_db,
    )
    mtr_stations_df = query_dataframe(
        """
        SELECT station_id, station_name, lines, district_code, lat, lon, is_interchange
        FROM bronze_mtr_stations
        ORDER BY station_id
        """,
        db_path=target_db,
    )
    mtr_edges_df = query_dataframe(
        """
        SELECT
            e.from_station,
            e.to_station,
            e.line_code,
            e.travel_minutes,
            s1.lat AS from_lat,
            s1.lon AS from_lon,
            s2.lat AS to_lat,
            s2.lon AS to_lon
        FROM bronze_mtr_edges e
        JOIN bronze_mtr_stations s1 ON e.from_station = s1.station_id
        JOIN bronze_mtr_stations s2 ON e.to_station = s2.station_id
        """,
        db_path=target_db,
    )

    scenarios_meta = [
        {
            "scenario_id": sc_id,
            "label": sc.label,
            "description": sc.description,
        }
        for sc_id, sc in cfg.scenarios.items()
    ]

    # Yearly HK-wide rollups per scenario
    hk_trajectories: dict[str, list[dict[str, Any]]] = {}
    for sc_id in cfg.scenarios:
        sc_slice = gap_df[gap_df["scenario_id"] == sc_id]
        rows: list[dict[str, Any]] = []
        for yr, grp in sc_slice.groupby("year"):
            rows.append(
                {
                    "year": int(yr),
                    "pop_65_plus": int(grp["scen_pop_65_plus"].sum()),
                    "pop_85_plus": int(grp["scen_pop_85_plus"].sum()),
                    "primary_care_gap_visits": int(grp["primary_care_gap_visits"].clip(lower=0).sum()),
                    "rche_bed_deficit": int(grp["rche_bed_deficit"].clip(lower=0).sum()),
                    "avg_demand_gap_index": round(float(grp["demand_gap_index"].mean()), 2),
                    "critical_districts": int((grp["severity_tier"] == "Critical").sum()),
                }
            )
        hk_trajectories[sc_id] = rows

    payload: dict[str, Any] = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "horizon": {
            "base_year": cfg.forecast_horizon.base_year,
            "end_year": cfg.forecast_horizon.end_year,
            "years": cfg.forecast_horizon.forecast_years,
        },
        "scenarios": scenarios_meta,
        "hk_trajectories": hk_trajectories,
        "districts": json.loads(districts_df.to_json(orient="records")),
        "district_forecasts": json.loads(
            gap_df[
                [
                    "district_code",
                    "district_name",
                    "district_name_zh",
                    "region",
                    "ha_cluster",
                    "year",
                    "scenario_id",
                    "pop_total",
                    "scen_pop_65_plus",
                    "scen_pop_85_plus",
                    "elderly_share_pct",
                    "super_aged_85_share_pct",
                    "quota_utilization_pct",
                    "primary_care_gap_visits",
                    "rolling_3yr_visit_deficit",
                    "cumulative_visit_deficit",
                    "bed_utilization_pct",
                    "rche_bed_deficit",
                    "rolling_3yr_bed_year_deficit",
                    "cumulative_bed_year_deficit",
                    "district_e2sfca_norm",
                    "avg_nearest_gopc_minutes",
                    "quota_pressure_score",
                    "bed_pressure_score",
                    "acuity_85_score",
                    "accessibility_penalty_score",
                    "demand_gap_index",
                    "gap_rank",
                    "yoy_rank_movement",
                    "severity_tier",
                ]
            ].to_json(orient="records")
        ),
        "tpus": json.loads(
            tpu_df[
                [
                    "tpu_code",
                    "tpu_name",
                    "district_code",
                    "district_name",
                    "region",
                    "ha_cluster",
                    "lat",
                    "lon",
                    "pop_65_plus_2026",
                    "pop_65_plus_2031",
                    "pop_85_plus_2031",
                    "elderly_share_2026_pct",
                    "elderly_5yr_growth_pct",
                    "existing_private_gp_clinics",
                    "e2sfca_composite_norm",
                    "nearest_gopc_minutes",
                    "nearest_mtr_station",
                    "nearest_mtr_walk_minutes",
                    "reachable_gopcs_30m",
                    "cluster_id",
                    "cluster_tier",
                    "is_spatial_outlier",
                    "capturable_private_visits_2031",
                    "est_annual_clinic_revenue_hkd_m",
                    "recommended_new_clinics",
                    "insurer_network_pressure_score",
                    "site_opportunity_score",
                    "site_priority_rank",
                ]
            ].to_json(orient="records")
        ),
        "facilities": json.loads(fac_df.to_json(orient="records")),
        "mtr_stations": json.loads(mtr_stations_df.to_json(orient="records")),
        "mtr_edges": json.loads(mtr_edges_df.to_json(orient="records")),
    }

    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_file
