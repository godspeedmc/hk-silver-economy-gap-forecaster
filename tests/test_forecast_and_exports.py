"""Tests for 3-scenario forecast ordering, Power BI star schema exports, and GitHub Pages JSON."""

from __future__ import annotations

import json
from pathlib import Path

from hk_silver_gap.config import REPO_ROOT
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

    # GitHub Pages JSON contract (including MTR network & 4-factor index sub-scores)
    out_json = export_pages_json(db_path=db_path, output_path=pages_json)
    assert out_json.exists()
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert len(payload["districts"]) == 18
    assert len(payload["scenarios"]) == 3
    assert len(payload["district_forecasts"]) == 18 * 6 * 3
    assert len(payload["tpus"]) >= 90
    assert len(payload["facilities"]) == 92
    assert len(payload["mtr_stations"]) >= 60
    assert len(payload["mtr_edges"]) >= 70
    sample_fc = payload["district_forecasts"][0]
    for key in (
        "quota_pressure_score",
        "bed_pressure_score",
        "acuity_85_score",
        "accessibility_penalty_score",
    ):
        assert key in sample_fc


def test_dashboards_have_no_carto_api_key_dependencies() -> None:
    """Regression guard ensuring neither GitHub Pages nor Streamlit relies on CARTO basemaps."""
    pages_html = (REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    streamlit_py = (REPO_ROOT / "app" / "streamlit_app.py").read_text(encoding="utf-8")

    assert "cartocdn.com" not in pages_html
    assert "carto.com" not in pages_html
    assert "carto-positron" not in streamlit_py
    assert "carto-darkmatter" not in streamlit_py


def test_dashboards_support_bilingual_en_zh_hk() -> None:
    """Regression guard ensuring EN / 繁體中文 language switcher exists in both dashboards."""
    from hk_silver_gap.i18n import STRINGS, t

    pages_html = (REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    streamlit_py = (REPO_ROOT / "app" / "streamlit_app.py").read_text(encoding="utf-8")

    assert "繁體中文" in pages_html
    assert "zh_HK" in pages_html
    assert "label/hk/${labelCode}/wgs84" in pages_html
    assert "hk_silver_gap.i18n" in streamlit_py
    assert "zh_HK" in streamlit_py
    assert set(STRINGS["en"].keys()) == set(STRINGS["zh_HK"].keys())
    assert "繁體中文" in t("lang_button", "en")
    assert "English" in t("lang_button", "zh_HK")
