"""Export DuckDB Power BI Star Schema tables to Parquet and CSV."""

from __future__ import annotations

from pathlib import Path

from hk_silver_gap.config import DB_PATH, PBI_DIR
from hk_silver_gap.warehouse.duckdb_runner import PBI_EXPORT_TABLES, query_dataframe


def export_powerbi_tables(
    *,
    db_path: Path | None = None,
    output_dir: Path | None = None,
) -> dict[str, int]:
    """Export all pbi_dim_* and pbi_fact_* tables to CSV and Parquet."""
    target_db = db_path or DB_PATH
    out_dir = output_dir or PBI_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    counts: dict[str, int] = {}
    for table in PBI_EXPORT_TABLES:
        df = query_dataframe(f"SELECT * FROM {table}", db_path=target_db)
        df.to_csv(out_dir / f"{table}.csv", index=False)
        df.to_parquet(out_dir / f"{table}.parquet", index=False)
        counts[table] = len(df)
    return counts
