"""DuckDB Bronze -> Silver -> Gold -> Power BI Star Schema Orchestrator & DQ Checks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from hk_silver_gap.config import (
    DB_PATH,
    RAW_DIR,
    REFERENCE_DIR,
    SQL_DIR,
    TopologyConfig,
    ensure_directories,
    load_config,
)

duckdb: Any
try:
    import duckdb as _duckdb

    duckdb = _duckdb
except ImportError:  # pragma: no cover
    duckdb = None


PBI_EXPORT_TABLES: tuple[str, ...] = (
    "pbi_dim_district",
    "pbi_dim_scenario",
    "pbi_dim_year",
    "pbi_dim_facility",
    "pbi_dim_tpu",
    "pbi_fact_district_gap_forecast",
    "pbi_fact_tpu_site_opportunity",
)

SQL_PIPELINE_FILES: tuple[str, ...] = (
    "bronze/01_schema.sql",
    "silver/02_silver_clean.sql",
    "gold/03_gold_capacity_gap.sql",
    "gold/04_gold_tpu_opportunity.sql",
    "powerbi/05_pbi_star_schema.sql",
)


@dataclass(frozen=True)
class WarehouseBuildSummary:
    db_path: str
    bronze_demographics_rows: int
    bronze_facilities_rows: int
    bronze_rches_rows: int
    gold_gap_rows: int
    gold_tpu_rows: int
    dq_checks_passed: list[str]


def _require_duckdb() -> Any:
    if duckdb is None:
        raise RuntimeError(
            "duckdb is not installed in this Python environment. "
            "Run `pip install -e .` to execute the DuckDB warehouse pipeline."
        )
    return duckdb


def _execute_sql_file(conn: Any, sql_path: Path) -> None:
    sql_text = sql_path.read_text(encoding="utf-8")
    conn.execute(sql_text)


def _load_csv_table(conn: Any, table_name: str, csv_path: Path) -> int:
    if not csv_path.exists():
        raise FileNotFoundError(f"Missing required input snapshot: {csv_path}")
    conn.execute(f"DELETE FROM {table_name}")
    conn.execute(
        f"INSERT INTO {table_name} BY NAME SELECT * FROM read_csv_auto('{csv_path.as_posix()}', header=true)"
    )
    row = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()
    return int(row[0]) if row else 0


def _load_config_tables(conn: Any, cfg: TopologyConfig) -> None:
    conn.execute("DELETE FROM bronze_scenarios")
    conn.executemany(
        "INSERT INTO bronze_scenarios VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                sc_id,
                sc.label,
                sc.description,
                sc.pop_65_growth_multiplier,
                sc.pop_85_growth_multiplier,
                sc.acuity_85_visit_multiplier,
                sc.acuity_85_bed_multiplier,
                sc.gopc_quota_annual_growth,
                sc.rche_bed_annual_growth,
                sc.private_diversion_relief,
            )
            for sc_id, sc in cfg.scenarios.items()
        ],
    )

    conn.execute("DELETE FROM bronze_district_meta")
    conn.executemany(
        "INSERT INTO bronze_district_meta VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                d.code,
                d.name,
                d.name_zh,
                d.region,
                d.ha_cluster,
                d.lat,
                d.lon,
                d.area_km2,
                d.median_household_income_hkd,
            )
            for d in cfg.districts
        ],
    )


def _run_dq_checks(conn: Any, expected_scenarios: int, expected_years: int) -> list[str]:
    passed: list[str] = []

    # 1. Exact 18 HK districts present in dim_district
    dist_cnt = int(conn.execute("SELECT COUNT(*) FROM pbi_dim_district").fetchone()[0])
    if dist_cnt != 18:
        raise ValueError(f"DQ check failed: expected 18 HK districts, found {dist_cnt}")
    passed.append("exact_18_hk_districts")

    # 2. Exact 18 * years * scenarios rows in gold_district_capacity_gap with zero duplicate keys
    expected_rows = 18 * expected_years * expected_scenarios
    gap_cnt = int(conn.execute("SELECT COUNT(*) FROM gold_district_capacity_gap").fetchone()[0])
    if gap_cnt != expected_rows:
        raise ValueError(f"DQ check failed: expected {expected_rows} gold gap rows, found {gap_cnt}")
    dup_cnt = int(
        conn.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT district_code, year, scenario_id, COUNT(*) AS c
                FROM gold_district_capacity_gap
                GROUP BY 1, 2, 3
                HAVING COUNT(*) > 1
            )
            """
        ).fetchone()[0]
    )
    if dup_cnt != 0:
        raise ValueError(f"DQ check failed: found {dup_cnt} duplicate keys in gold_district_capacity_gap")
    passed.append("gold_gap_complete_and_unique")

    # 3. Demand-Gap Index strictly within [0, 100] and non-null
    bad_idx = int(
        conn.execute(
            """
            SELECT COUNT(*) FROM gold_district_capacity_gap
            WHERE demand_gap_index IS NULL OR demand_gap_index < 0 OR demand_gap_index > 100
            """
        ).fetchone()[0]
    )
    if bad_idx != 0:
        raise ValueError(f"DQ check failed: {bad_idx} rows have invalid demand_gap_index")
    passed.append("demand_gap_index_bounded_0_100")

    # 4. RANK() OVER covers 1..18 cleanly per (year, scenario_id)
    bad_ranks = int(
        conn.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT year, scenario_id, MIN(gap_rank) AS mn, MAX(gap_rank) AS mx
                FROM gold_district_capacity_gap
                GROUP BY 1, 2
                HAVING mn != 1 OR mx != 18
            )
            """
        ).fetchone()[0]
    )
    if bad_ranks != 0:
        raise ValueError(f"DQ check failed: {bad_ranks} (year, scenario) slices have broken gap_rank")
    passed.append("window_rank_1_to_18_valid")

    # 5. TPU opportunity scores bounded [0, 100]
    bad_tpu = int(
        conn.execute(
            """
            SELECT COUNT(*) FROM gold_tpu_clinic_opportunity
            WHERE site_opportunity_score IS NULL
               OR site_opportunity_score < 0
               OR site_opportunity_score > 100
            """
        ).fetchone()[0]
    )
    if bad_tpu != 0:
        raise ValueError(f"DQ check failed: {bad_tpu} TPU rows have invalid site_opportunity_score")
    passed.append("tpu_site_opportunity_bounded_0_100")

    return passed


def build_warehouse(
    *,
    db_path: Path | None = None,
    raw_dir: Path | None = None,
    reference_dir: Path | None = None,
    sql_dir: Path | None = None,
    cfg: TopologyConfig | None = None,
) -> WarehouseBuildSummary:
    """Build or refresh the DuckDB Bronze -> Silver -> Gold -> Power BI warehouse."""
    ensure_directories()
    ddb = _require_duckdb()
    config = cfg or load_config()
    target_db = db_path or DB_PATH
    target_db.parent.mkdir(parents=True, exist_ok=True)
    r_dir = raw_dir or RAW_DIR
    ref_dir = reference_dir or REFERENCE_DIR
    s_dir = sql_dir or SQL_DIR

    conn = ddb.connect(str(target_db))
    try:
        # Step 1: Bronze schema
        _execute_sql_file(conn, s_dir / SQL_PIPELINE_FILES[0])

        # Step 2: Load Bronze tables
        demo_rows = _load_csv_table(conn, "bronze_demographics", r_dir / "csd_district_age_projections.csv")
        fac_rows = _load_csv_table(conn, "bronze_facilities", r_dir / "ha_gopc_ehc_facilities.csv")
        rche_rows = _load_csv_table(conn, "bronze_rches", r_dir / "swd_rche_facilities.csv")
        _load_csv_table(conn, "bronze_tpus", ref_dir / "hk_tpu_demographics.csv")
        _load_csv_table(conn, "bronze_mtr_stations", ref_dir / "hk_mtr_stations.csv")
        _load_csv_table(conn, "bronze_mtr_edges", ref_dir / "hk_mtr_edges.csv")
        _load_config_tables(conn, config)

        # Load spatial scores if already computed
        spatial_csv = ref_dir / "tpu_spatial_scores.csv"
        if spatial_csv.exists():
            _load_csv_table(conn, "bronze_tpu_spatial_scores", spatial_csv)

        # Step 3: Execute Silver -> Gold -> Power BI SQL layers
        for rel_sql in SQL_PIPELINE_FILES[1:]:
            _execute_sql_file(conn, s_dir / rel_sql)

        dq_passed = _run_dq_checks(
            conn,
            expected_scenarios=len(config.scenarios),
            expected_years=len(config.forecast_horizon.forecast_years),
        )

        gold_gap_rows = int(conn.execute("SELECT COUNT(*) FROM gold_district_capacity_gap").fetchone()[0])
        gold_tpu_rows = int(conn.execute("SELECT COUNT(*) FROM gold_tpu_clinic_opportunity").fetchone()[0])
    finally:
        conn.close()

    return WarehouseBuildSummary(
        db_path=str(target_db),
        bronze_demographics_rows=demo_rows,
        bronze_facilities_rows=fac_rows,
        bronze_rches_rows=rche_rows,
        gold_gap_rows=gold_gap_rows,
        gold_tpu_rows=gold_tpu_rows,
        dq_checks_passed=dq_passed,
    )


def load_spatial_scores_into_warehouse(
    spatial_df: pd.DataFrame,
    *,
    db_path: Path | None = None,
    raw_dir: Path | None = None,
    reference_dir: Path | None = None,
    sql_dir: Path | None = None,
) -> WarehouseBuildSummary:
    """Persist computed TPU spatial scores and refresh Gold + Power BI layers."""
    ref_dir = reference_dir or REFERENCE_DIR
    ref_dir.mkdir(parents=True, exist_ok=True)
    spatial_csv = ref_dir / "tpu_spatial_scores.csv"
    spatial_df.to_csv(spatial_csv, index=False)
    return build_warehouse(db_path=db_path, raw_dir=raw_dir, reference_dir=ref_dir, sql_dir=sql_dir)


def query_dataframe(sql: str, *, db_path: Path | None = None) -> pd.DataFrame:
    """Execute a read-only DuckDB query and return a pandas DataFrame."""
    ddb = _require_duckdb()
    target_db = db_path or DB_PATH
    conn = ddb.connect(str(target_db), read_only=True)
    try:
        return conn.execute(sql).df()
    finally:
        conn.close()
