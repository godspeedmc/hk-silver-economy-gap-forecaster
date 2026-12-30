"""K-Means + DBSCAN TPU Clustering for Private Clinic & Insurer Network Site Selection."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN, KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from hk_silver_gap.config import DB_PATH, RAW_DIR, REFERENCE_DIR, SpatialConfig, load_config
from hk_silver_gap.spatial.network_accessibility import compute_e2sfca_accessibility
from hk_silver_gap.warehouse.duckdb_runner import load_spatial_scores_into_warehouse

TIER_LABELS_BY_PRIORITY: tuple[str, ...] = (
    "Tier 1: Prime Private Clinic Hub",
    "Tier 2: High-Acuity RCHE Deficit Zone",
    "Tier 3: Insurer Network Watchlist",
    "Tier 4: Well-Served Baseline",
)


@dataclass(frozen=True)
class ClusteringSummary:
    tpu_count: int
    n_clusters: int
    silhouette: float
    spatial_outlier_count: int
    tier_counts: dict[str, int]
    output_csv: str


def cluster_tpus(
    spatial_df: pd.DataFrame,
    tpu_demo_df: pd.DataFrame,
    *,
    spatial_cfg: SpatialConfig | None = None,
) -> tuple[pd.DataFrame, ClusteringSummary]:
    """Cluster TPUs into 4 actionable expansion tiers using K-Means + DBSCAN outlier detection."""
    cfg = spatial_cfg or load_config().spatial_config
    merged = spatial_df.merge(
        tpu_demo_df[
            [
                "tpu_code",
                "pop_65_plus_2026",
                "pop_65_plus_2031",
                "elderly_share_2026_pct",
                "super_aged_85_share_2026_pct",
                "elderly_5yr_growth_pct",
                "existing_private_gp_clinics",
                "lat",
                "lon",
            ]
        ],
        on="tpu_code",
        how="inner",
    )

    feature_cols = [
        "pop_65_plus_2031",
        "elderly_share_2026_pct",
        "super_aged_85_share_2026_pct",
        "e2sfca_composite_norm",
        "nearest_gopc_minutes",
        "elderly_5yr_growth_pct",
    ]
    x_raw = merged[feature_cols].to_numpy(dtype=float)
    scaler = StandardScaler()
    x_scaled = scaler.fit_transform(x_raw)

    k = min(cfg.kmeans_clusters, max(2, len(merged) - 1))
    km = KMeans(n_clusters=k, n_init=20, random_state=cfg.random_state)
    raw_labels = km.fit_predict(x_scaled)
    sil = float(silhouette_score(x_scaled, raw_labels)) if k > 1 and len(merged) > k else 0.0

    # Rank clusters deterministically by need priority:
    # high 65+ volume + high elderly share + high 85+ share + LOW accessibility + high travel time
    merged["_raw_cluster"] = raw_labels
    centroids = merged.groupby("_raw_cluster")[feature_cols].mean()

    def _z(col: str) -> pd.Series:
        s = centroids[col]
        std = float(s.std())
        return (s - float(s.mean())) / (std if std > 1e-9 else 1.0)

    priority_score = (
        0.30 * _z("pop_65_plus_2031")
        + 0.25 * _z("elderly_share_2026_pct")
        + 0.15 * _z("super_aged_85_share_2026_pct")
        - 0.20 * _z("e2sfca_composite_norm")
        + 0.10 * _z("nearest_gopc_minutes")
    )
    ordered_raw = priority_score.sort_values(ascending=False).index.tolist()
    cluster_remap = {int(old): new_idx for new_idx, old in enumerate(ordered_raw)}

    # DBSCAN on geographic coordinates + nearest GOPC travel time to flag remote island/rural pockets
    geo_x = StandardScaler().fit_transform(merged[["lat", "lon", "nearest_gopc_minutes"]].to_numpy(dtype=float))
    db = DBSCAN(eps=0.85, min_samples=3)
    db_labels = db.fit_predict(geo_x)

    out = spatial_df.copy()
    mapped_ids = [cluster_remap[int(c)] for c in raw_labels]
    out["cluster_id"] = mapped_ids
    out["cluster_tier"] = [
        TIER_LABELS_BY_PRIORITY[min(cid, len(TIER_LABELS_BY_PRIORITY) - 1)] for cid in mapped_ids
    ]
    out["is_spatial_outlier"] = [bool(lbl == -1) for lbl in db_labels]

    tier_counts = out["cluster_tier"].value_counts().to_dict()
    summary = ClusteringSummary(
        tpu_count=len(out),
        n_clusters=k,
        silhouette=round(sil, 4),
        spatial_outlier_count=int(np.sum(db_labels == -1)),
        tier_counts={str(key): int(val) for key, val in tier_counts.items()},
        output_csv="",
    )
    return out, summary


def run_spatial_pipeline(
    *,
    raw_dir: Path | None = None,
    reference_dir: Path | None = None,
    db_path: Path | None = None,
    update_warehouse: bool = True,
) -> tuple[pd.DataFrame, ClusteringSummary]:
    """Execute E2SFCA spatial accessibility + K-Means/DBSCAN TPU clustering and persist to DuckDB."""
    r_dir = raw_dir or RAW_DIR
    ref_dir = reference_dir or REFERENCE_DIR
    cfg = load_config()

    access_res = compute_e2sfca_accessibility(
        raw_dir=r_dir,
        reference_dir=ref_dir,
        spatial_cfg=cfg.spatial_config,
    )
    tpu_demo_df = pd.read_csv(ref_dir / "hk_tpu_demographics.csv", dtype={"tpu_code": str})
    clustered_df, summary = cluster_tpus(
        access_res.scores_df,
        tpu_demo_df,
        spatial_cfg=cfg.spatial_config,
    )

    out_csv = ref_dir / "tpu_spatial_scores.csv"
    clustered_df.to_csv(out_csv, index=False)

    if update_warehouse:
        load_spatial_scores_into_warehouse(
            clustered_df,
            db_path=db_path or DB_PATH,
            raw_dir=r_dir,
            reference_dir=ref_dir,
        )

    final_summary = ClusteringSummary(
        tpu_count=summary.tpu_count,
        n_clusters=summary.n_clusters,
        silhouette=summary.silhouette,
        spatial_outlier_count=summary.spatial_outlier_count,
        tier_counts=summary.tier_counts,
        output_csv=str(out_csv),
    )
    return clustered_df, final_summary
