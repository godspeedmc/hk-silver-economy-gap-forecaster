"""Tests for GeoPandas + NetworkX multi-modal E2SFCA and K-Means/DBSCAN TPU clustering."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from hk_silver_gap.ingest.bootstrap import run_bootstrap
from hk_silver_gap.spatial.network_accessibility import compute_e2sfca_accessibility
from hk_silver_gap.spatial.tpu_clustering import cluster_tpus, run_spatial_pipeline
from hk_silver_gap.warehouse.duckdb_runner import build_warehouse, query_dataframe


def test_e2sfca_multimodal_accessibility_properties(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    ref_dir = tmp_path / "reference"
    run_bootstrap(raw_dir=raw_dir, reference_dir=ref_dir, seed=42)

    res = compute_e2sfca_accessibility(raw_dir=raw_dir, reference_dir=ref_dir)
    assert res.graph_nodes > 200
    assert res.graph_edges > 400
    assert len(res.scores_df) >= 90

    df = res.scores_df
    assert df["e2sfca_composite_norm"].between(0.0, 1.0).all()
    assert (df["nearest_gopc_minutes"] > 0).all()
    assert (df["nearest_gopc_minutes"] <= 45.0).all()
    assert not df[["e2sfca_gopc_score", "e2sfca_rche_score", "e2sfca_composite_norm"]].isna().any().any()


def test_tpu_clustering_and_warehouse_integration(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    ref_dir = tmp_path / "reference"
    db_path = tmp_path / "spatial.duckdb"
    run_bootstrap(raw_dir=raw_dir, reference_dir=ref_dir, seed=42)
    build_warehouse(db_path=db_path, raw_dir=raw_dir, reference_dir=ref_dir)

    # First check direct clustering determinism
    access_res = compute_e2sfca_accessibility(raw_dir=raw_dir, reference_dir=ref_dir)
    tpu_demo = pd.read_csv(ref_dir / "hk_tpu_demographics.csv", dtype={"tpu_code": str})
    clustered_a, summary_a = cluster_tpus(access_res.scores_df, tpu_demo)
    clustered_b, _ = cluster_tpus(access_res.scores_df, tpu_demo)

    assert summary_a.n_clusters == 4
    assert summary_a.silhouette > 0.0
    assert (clustered_a["cluster_id"].to_numpy() == clustered_b["cluster_id"].to_numpy()).all()
    assert "Tier 1: Prime Private Clinic Hub" in summary_a.tier_counts

    # End-to-end spatial pipeline updates DuckDB Gold TPU opportunity table
    _, summary = run_spatial_pipeline(
        raw_dir=raw_dir,
        reference_dir=ref_dir,
        db_path=db_path,
        update_warehouse=True,
    )
    assert Path(summary.output_csv).exists()

    gold_tpu = query_dataframe(
        "SELECT * FROM gold_tpu_clinic_opportunity ORDER BY site_priority_rank",
        db_path=db_path,
    )
    assert len(gold_tpu) == summary.tpu_count
    assert int(gold_tpu.iloc[0]["site_priority_rank"]) == 1
    assert (gold_tpu["site_opportunity_score"].between(0.0, 100.0)).all()
    assert (gold_tpu["est_annual_clinic_revenue_hkd_m"] > 0).all()
