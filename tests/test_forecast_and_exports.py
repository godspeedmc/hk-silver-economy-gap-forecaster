"""Tests for 3-scenario forecast ordering, Power BI star schema exports, and GitHub Pages JSON."""

from __future__ import annotations

import json
from pathlib import Path

from hk_silver_gap.export.pages_export import export_pages_json
from hk_silver_gap.export.pbi_export import export_powerbi_tables
from hk_silver_gap.forecast.scenario_engine import run_forecast_summary
from hk_silver_gap.ingest.bootstrap import run_bootstrap
from hk_silver_gap.spatial.tpu_clustering import run_spatial_pipeline
from hk_silver_gap.warehouse.duckdb_runner import PBI_EXPORT_TABLES, build_warehouse


def test_forecast_scenarios_and_exports_end_to_end(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    ref_dir = tmp_path / "reference"
    db_path = tmp_path / "e2e.duckdb"
    art_dir = tmp_path / "artifacts"
    pbi_dir = tmp_path / "pbi"
    pages_json = tmp_path / "docs" / "data" / "latest.json"

    run_bootstrap(raw_dir=raw_dir, reference_dir=ref_dir, seed=42)
    build_warehouse(db_path=db_path, raw_dir=raw_dir, reference_dir=ref_dir)
    run_spatial_pipeline(raw_dir=raw_dir, reference_dir=ref_dir, db_path=db_path, update_warehouse=True)

    artifact = run_forecast_summary(db_path=db_path, artifact_dir=art_dir)
    assert artifact.artifact_path.exists()
    assert artifact.scenario_count == 3

    summary = json.loads(artifact.artifact_path.read_text(encoding="utf-8"))
    sc = summary["scenarios"]
    # Scenario monotonicity in 2031: High-Acuity Surge >= Baseline >= Policy + Private Expansion
    assert sc["high_acuity_85_surge"]["hk_bed_deficit_2031"] >= sc["baseline"]["hk_bed_deficit_2031"]
    assert sc["baseline"]["hk_bed_deficit_2031"] >= sc["policy_private_expansion"]["hk_bed_deficit_2031"]
    assert sc["high_acuity_85_surge"]["hk_visit_deficit_2031"] >= sc["baseline"]["hk_visit_deficit_2031"]
    assert sc["baseline"]["hk_visit_deficit_2031"] >= sc["policy_private_expansion"]["hk_visit_deficit_2031"]

    # Power BI exports
    pbi_counts = export_powerbi_tables(db_path=db_path, output_dir=pbi_dir)
    assert set(pbi_counts.keys()) == set(PBI_EXPORT_TABLES)
    for table in PBI_EXPORT_TABLES:
        assert (pbi_dir / f"{table}.csv").exists()
        assert (pbi_dir / f"{table}.parquet").exists()
        assert pbi_counts[table] > 0

    # GitHub Pages JSON contract
    out_json = export_pages_json(db_path=db_path, output_path=pages_json)
    assert out_json.exists()
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert len(payload["districts"]) == 18
    assert len(payload["scenarios"]) == 3
    assert len(payload["district_forecasts"]) == 18 * 6 * 3
    assert len(payload["tpus"]) >= 90
    assert len(payload["facilities"]) == 92
