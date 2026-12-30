"""5-Year (2026-2031) Multi-Scenario Capacity Gap Forecast & Sensitivity Engine."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hk_silver_gap.config import DB_PATH, REPO_ROOT, load_config
from hk_silver_gap.warehouse.duckdb_runner import query_dataframe

ARTIFACT_DIR = REPO_ROOT / "models" / "artifacts"


@dataclass(frozen=True)
class ForecastArtifact:
    artifact_path: Path
    scenario_count: int
    top_deficit_district_2031: str
    hk_total_rche_bed_deficit_2031_baseline: int
    hk_total_visit_deficit_2031_baseline: int
    top_tpu_opportunity: str


def run_forecast_summary(
    *,
    db_path: Path | None = None,
    artifact_dir: Path | None = None,
) -> ForecastArtifact:
    """Compute executive 2026-2031 scenario KPIs, sensitivity deltas, and top TPU recommendations."""
    cfg = load_config()
    target_db = db_path or DB_PATH
    out_dir = artifact_dir or ARTIFACT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    gap_df = query_dataframe("SELECT * FROM gold_district_capacity_gap", db_path=target_db)
    tpu_df = query_dataframe("SELECT * FROM gold_tpu_clinic_opportunity ORDER BY site_priority_rank", db_path=target_db)

    scenario_kpis: dict[str, Any] = {}
    for sc_id, sc_cfg in cfg.scenarios.items():
        sc_slice = gap_df[gap_df["scenario_id"] == sc_id]
        y26 = sc_slice[sc_slice["year"] == 2026]
        y31 = sc_slice[sc_slice["year"] == 2031].sort_values("gap_rank")

        visit_def_2026 = int(y26["primary_care_gap_visits"].clip(lower=0).sum())
        visit_def_2031 = int(y31["primary_care_gap_visits"].clip(lower=0).sum())
        bed_def_2026 = int(y26["rche_bed_deficit"].clip(lower=0).sum())
        bed_def_2031 = int(y31["rche_bed_deficit"].clip(lower=0).sum())
        cum_visit_def = int(y31["cumulative_visit_deficit"].sum())
        cum_bed_yr_def = int(y31["cumulative_bed_year_deficit"].sum())

        top5 = [
            {
                "gap_rank": int(r["gap_rank"]),
                "district_code": str(r["district_code"]),
                "district_name": str(r["district_name"]),
                "ha_cluster": str(r["ha_cluster"]),
                "demand_gap_index": float(r["demand_gap_index"]),
                "elderly_share_pct": float(r["elderly_share_pct"]),
                "quota_utilization_pct": float(r["quota_utilization_pct"]),
                "bed_utilization_pct": float(r["bed_utilization_pct"]),
                "primary_care_gap_visits": int(r["primary_care_gap_visits"]),
                "rche_bed_deficit": int(r["rche_bed_deficit"]),
                "severity_tier": str(r["severity_tier"]),
            }
            for _, r in y31.head(5).iterrows()
        ]

        yearly_series = []
        for yr, grp in sc_slice.groupby("year"):
            yearly_series.append(
                {
                    "year": int(yr),
                    "pop_65_plus": int(grp["scen_pop_65_plus"].sum()),
                    "pop_85_plus": int(grp["scen_pop_85_plus"].sum()),
                    "primary_care_visit_deficit": int(grp["primary_care_gap_visits"].clip(lower=0).sum()),
                    "rche_bed_deficit": int(grp["rche_bed_deficit"].clip(lower=0).sum()),
                    "avg_demand_gap_index": round(float(grp["demand_gap_index"].mean()), 2),
                    "critical_district_count": int((grp["severity_tier"] == "Critical").sum()),
                }
            )

        scenario_kpis[sc_id] = {
            "label": sc_cfg.label,
            "description": sc_cfg.description,
            "hk_pop_65_plus_2026": int(y26["scen_pop_65_plus"].sum()),
            "hk_pop_65_plus_2031": int(y31["scen_pop_65_plus"].sum()),
            "hk_pop_85_plus_2026": int(y26["scen_pop_85_plus"].sum()),
            "hk_pop_85_plus_2031": int(y31["scen_pop_85_plus"].sum()),
            "hk_visit_deficit_2026": visit_def_2026,
            "hk_visit_deficit_2031": visit_def_2031,
            "hk_bed_deficit_2026": bed_def_2026,
            "hk_bed_deficit_2031": bed_def_2031,
            "hk_cumulative_visit_deficit_2026_2031": cum_visit_def,
            "hk_cumulative_bed_year_deficit_2026_2031": cum_bed_yr_def,
            "critical_districts_2031": int((y31["severity_tier"] == "Critical").sum()),
            "top_5_districts_2031": top5,
            "yearly_trajectory": yearly_series,
        }

    # Sensitivity vs baseline in 2031
    base_2031 = scenario_kpis["baseline"]
    sensitivity_vs_baseline = {
        sc_id: {
            "bed_deficit_delta_2031": sc_val["hk_bed_deficit_2031"] - base_2031["hk_bed_deficit_2031"],
            "visit_deficit_delta_2031": sc_val["hk_visit_deficit_2031"] - base_2031["hk_visit_deficit_2031"],
        }
        for sc_id, sc_val in scenario_kpis.items()
        if sc_id != "baseline"
    }

    top_10_tpus = [
        {
            "site_priority_rank": int(r["site_priority_rank"]),
            "tpu_code": str(r["tpu_code"]),
            "tpu_name": str(r["tpu_name"]),
            "district_code": str(r["district_code"]),
            "district_name": str(r["district_name"]),
            "cluster_tier": str(r["cluster_tier"]),
            "site_opportunity_score": float(r["site_opportunity_score"]),
            "insurer_network_pressure_score": float(r["insurer_network_pressure_score"]),
            "e2sfca_composite_norm": float(r["e2sfca_composite_norm"]),
            "nearest_gopc_minutes": float(r["nearest_gopc_minutes"]),
            "pop_65_plus_2031": int(r["pop_65_plus_2031"]),
            "est_annual_clinic_revenue_hkd_m": float(r["est_annual_clinic_revenue_hkd_m"]),
            "recommended_new_clinics": float(r["recommended_new_clinics"]),
        }
        for _, r in tpu_df.head(10).iterrows()
    ]

    summary_payload = {
        "forecast_horizon": {"base_year": 2026, "end_year": 2031},
        "scenarios": scenario_kpis,
        "sensitivity_vs_baseline_2031": sensitivity_vs_baseline,
        "top_10_private_clinic_tpus": top_10_tpus,
        "total_private_market_opportunity_hkd_m_2031": round(
            float(tpu_df.head(15)["est_annual_clinic_revenue_hkd_m"].sum()), 2
        ),
    }

    artifact_path = out_dir / "forecast_summary.json"
    artifact_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

    top_dist = base_2031["top_5_districts_2031"][0]["district_name"]
    top_tpu = f"{top_10_tpus[0]['tpu_code']} {top_10_tpus[0]['tpu_name']}"

    return ForecastArtifact(
        artifact_path=artifact_path,
        scenario_count=len(scenario_kpis),
        top_deficit_district_2031=str(top_dist),
        hk_total_rche_bed_deficit_2031_baseline=int(base_2031["hk_bed_deficit_2031"]),
        hk_total_visit_deficit_2031_baseline=int(base_2031["hk_visit_deficit_2031"]),
        top_tpu_opportunity=top_tpu,
    )
