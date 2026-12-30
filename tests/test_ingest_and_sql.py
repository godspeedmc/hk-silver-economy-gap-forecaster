"""Tests for HK open-data bootstrap, live-fetch fallback, and DuckDB Medallion SQL."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from hk_silver_gap.ingest.bootstrap import run_bootstrap
from hk_silver_gap.ingest.sources import (
    ingest_all_sources,
    parse_ha_gopc_payload,
    parse_swd_rche_payload,
)
from hk_silver_gap.warehouse.duckdb_runner import build_warehouse, query_dataframe


def test_bootstrap_and_offline_ingest(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    ref_dir = tmp_path / "reference"

    counts = run_bootstrap(raw_dir=raw_dir, reference_dir=ref_dir, seed=42)
    assert counts["demographics_rows"] == 18 * 8  # 18 districts x 2024..2031
    assert counts["gopc_ehc_facilities"] == 74 + 18
    assert counts["swd_rche_facilities"] >= 500
    assert counts["tpu_units"] >= 90
    assert counts["mtr_stations"] >= 60

    results = ingest_all_sources(source="all", allow_live=False, raw_dir=raw_dir)
    assert len(results) == 3
    assert all(r.status == "fallback_snapshot" and r.row_count > 0 for r in results)


def test_live_payload_parsers() -> None:
    gopc_df = parse_ha_gopc_payload(
        [
            {
                "clinic_name": "East Kowloon GOPC",
                "district_code": "WTS",
                "cluster_code": "KCC",
                "lat": 22.339,
                "lon": 114.198,
                "daily_quota_slots": 310,
                "annual_quota_visits": 92000,
            }
        ]
    )
    assert gopc_df is not None
    assert len(gopc_df) == 1
    assert gopc_df.iloc[0]["data_source_type"] == "official_api"

    rche_df = parse_swd_rche_payload(
        {
            "data": [
                {
                    "home_name": "Wong Tai Sin Care Home",
                    "district_code": "WTS",
                    "lat": 22.342,
                    "lon": 114.194,
                    "licensed_beds": 120,
                    "subsidized_beds": 80,
                }
            ]
        }
    )
    assert rche_df is not None
    assert len(rche_df) == 1
    assert int(rche_df.iloc[0]["licensed_beds"]) == 120


def test_duckdb_medallion_sql_and_window_functions(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    ref_dir = tmp_path / "reference"
    db_path = tmp_path / "test.duckdb"

    run_bootstrap(raw_dir=raw_dir, reference_dir=ref_dir, seed=42)
    summary = build_warehouse(db_path=db_path, raw_dir=raw_dir, reference_dir=ref_dir)

    assert summary.gold_gap_rows == 18 * 6 * 3  # 18 districts x 6 years x 3 scenarios
    assert "window_rank_1_to_18_valid" in summary.dq_checks_passed
    assert "demand_gap_index_bounded_0_100" in summary.dq_checks_passed

    # Verify Wong Tai Sin / Kwun Tong / Sham Shui Po exhibit high elderly ratios (>25% by 2026)
    df_2026 = query_dataframe(
        """
        SELECT district_code, elderly_share_pct, gap_rank, rolling_3yr_bed_year_deficit, cumulative_bed_year_deficit
        FROM gold_district_capacity_gap
        WHERE scenario_id = 'baseline' AND year = 2026
        """,
        db_path=db_path,
    )
    assert len(df_2026) == 18
    by_code = df_2026.set_index("district_code")
    for older_dist in ("WTS", "KT", "SSP"):
        assert float(by_code.loc[older_dist, "elderly_share_pct"]) >= 25.0

    # Verify cumulative window is monotonically non-decreasing across 2026..2031
    wts_series: pd.DataFrame = query_dataframe(
        """
        SELECT year, cumulative_bed_year_deficit
        FROM gold_district_capacity_gap
        WHERE scenario_id = 'baseline' AND district_code = 'WTS'
        ORDER BY year
        """,
        db_path=db_path,
    )
    diffs = wts_series["cumulative_bed_year_deficit"].diff().dropna()
    assert (diffs >= 0).all()
