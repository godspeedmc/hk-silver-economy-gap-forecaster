"""Multi-modal GeoPandas (EPSG:2326 HK1980 Grid) + NetworkX E2SFCA Accessibility Engine."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
from shapely.geometry import Point

from hk_silver_gap.config import RAW_DIR, REFERENCE_DIR, CatchmentBand, SpatialConfig, load_config

HK1980_EPSG = "EPSG:2326"
WGS84_EPSG = "EPSG:4326"


@dataclass(frozen=True)
class SpatialAccessibilityResult:
    scores_df: pd.DataFrame
    graph_nodes: int
    graph_edges: int
    mean_nearest_gopc_min: float
    mean_e2sfca_norm: float


def _to_hk1980_gdf(df: pd.DataFrame, lon_col: str = "lon", lat_col: str = "lat") -> gpd.GeoDataFrame:
    """Convert a lon/lat DataFrame into a GeoDataFrame projected to HK1980 Grid (meters)."""
    geom = [Point(float(x), float(y)) for x, y in zip(df[lon_col], df[lat_col], strict=True)]
    gdf = gpd.GeoDataFrame(df.copy(), geometry=geom, crs=WGS84_EPSG)
    return gdf.to_crs(HK1980_EPSG)


def _access_time_minutes(dist_m: float, cfg: SpatialConfig, *, include_mtr_boarding: bool = False) -> float:
    """Convert metric distance into realistic HK walking or feeder-bus travel minutes."""
    dist_km = max(dist_m, 0.0) / 1000.0
    # Urban circuity factor (Hong Kong terraced topography & footbridges)
    effective_km = dist_km * 1.25
    walk_min = (effective_km / cfg.walk_speed_kmh) * 60.0
    if effective_km <= 1.2:
        base_min = walk_min
    else:
        # Feeder green minibus / KMB / Citybus wait + ride time
        bus_min = 5.5 + (effective_km / cfg.feeder_bus_speed_kmh) * 60.0
        base_min = min(walk_min, bus_min)
    if include_mtr_boarding:
        base_min += cfg.mtr_boarding_penalty_min
    return round(base_min, 2)


def _decay_weight(travel_min: float, bands: list[CatchmentBand]) -> float:
    """Stepped Gaussian impedance weight for E2SFCA catchment bands."""
    for band in bands:
        if travel_min <= band.max_min:
            return band.weight
    return 0.0


def build_multimodal_network(
    tpus_gdf: gpd.GeoDataFrame,
    facilities_gdf: gpd.GeoDataFrame,
    rches_gdf: gpd.GeoDataFrame,
    mtr_stations_gdf: gpd.GeoDataFrame,
    mtr_edges_df: pd.DataFrame,
    cfg: SpatialConfig,
) -> nx.Graph:
    """Build an undirected multi-modal walking + feeder-bus + MTR transit graph in NetworkX."""
    graph: nx.Graph = nx.Graph()

    # 1. MTR station nodes & official rail line edges
    for _, row in mtr_stations_gdf.iterrows():
        graph.add_node(
            f"MTR:{row['station_id']}",
            node_type="mtr",
            station_name=str(row["station_name"]),
            district_code=str(row["district_code"]),
            x=float(row.geometry.x),
            y=float(row.geometry.y),
        )

    for _, row in mtr_edges_df.iterrows():
        u = f"MTR:{row['from_station']}"
        v = f"MTR:{row['to_station']}"
        w = float(row["travel_minutes"])
        if graph.has_edge(u, v):
            if w < graph[u][v]["weight"]:
                graph[u][v]["weight"] = w
        else:
            graph.add_edge(u, v, weight=w, mode="mtr")

    mtr_coords = np.column_stack([mtr_stations_gdf.geometry.x.to_numpy(), mtr_stations_gdf.geometry.y.to_numpy()])
    mtr_ids = [f"MTR:{s}" for s in mtr_stations_gdf["station_id"]]

    # 2. TPU nodes connected to nearest 2 MTR stations (walking / feeder bus)
    tpu_coords = np.column_stack([tpus_gdf.geometry.x.to_numpy(), tpus_gdf.geometry.y.to_numpy()])
    for idx, (_, row) in enumerate(tpus_gdf.iterrows()):
        t_node = f"TPU:{row['tpu_code']}"
        graph.add_node(
            t_node,
            node_type="tpu",
            district_code=str(row["district_code"]),
            pop_65_plus=int(row["pop_65_plus_2026"]),
        )
        dists = np.hypot(mtr_coords[:, 0] - tpu_coords[idx, 0], mtr_coords[:, 1] - tpu_coords[idx, 1])
        nearest_idx = np.argsort(dists)[:2]
        for j in nearest_idx:
            d_m = float(dists[j])
            if d_m <= 9500.0:
                t_min = _access_time_minutes(d_m, cfg, include_mtr_boarding=True)
                graph.add_edge(t_node, mtr_ids[int(j)], weight=t_min, mode="access_mtr")

    # 3. Primary care facilities (HA GOPC & DH EHC)
    fac_coords = np.column_stack([facilities_gdf.geometry.x.to_numpy(), facilities_gdf.geometry.y.to_numpy()])
    for idx, (_, row) in enumerate(facilities_gdf.iterrows()):
        f_node = f"FAC:{row['facility_id']}"
        graph.add_node(
            f_node,
            node_type="facility",
            district_code=str(row["district_code"]),
            supply=float(row["annual_quota_visits"]),
        )
        # Connect to nearest 2 MTR stations (egress walk/feeder)
        dists_mtr = np.hypot(mtr_coords[:, 0] - fac_coords[idx, 0], mtr_coords[:, 1] - fac_coords[idx, 1])
        for j in np.argsort(dists_mtr)[:2]:
            d_m = float(dists_mtr[j])
            if d_m <= 8000.0:
                egress_min = _access_time_minutes(d_m, cfg, include_mtr_boarding=False)
                graph.add_edge(f_node, mtr_ids[int(j)], weight=egress_min, mode="egress_mtr")

        # Direct walking / feeder-bus edges to nearby TPUs within 5.5 km
        dists_tpu = np.hypot(tpu_coords[:, 0] - fac_coords[idx, 0], tpu_coords[:, 1] - fac_coords[idx, 1])
        for t_idx in np.where(dists_tpu <= 5500.0)[0]:
            t_node = f"TPU:{tpus_gdf.iloc[int(t_idx)]['tpu_code']}"
            direct_min = _access_time_minutes(float(dists_tpu[t_idx]), cfg, include_mtr_boarding=False)
            graph.add_edge(t_node, f_node, weight=direct_min, mode="direct_walk_bus")

    # 4. RCHE facilities aggregated by nearest TPU/district nodes for fast E2SFCA
    rche_coords = np.column_stack([rches_gdf.geometry.x.to_numpy(), rches_gdf.geometry.y.to_numpy()])
    # Group RCHEs into spatial micro-clusters (~district x care_tier centroids) to keep Dijkstra fast & exact
    rche_grouped = (
        rches_gdf.assign(_x=rche_coords[:, 0], _y=rche_coords[:, 1])
        .groupby(["district_code", "care_tier"], as_index=False)
        .agg(licensed_beds=("licensed_beds", "sum"), x=("_x", "mean"), y=("_y", "mean"))
    )
    for idx, row in rche_grouped.iterrows():
        r_node = f"RCHE_HUB:{row['district_code']}:{row['care_tier']}:{idx}"
        rx, ry = float(row["x"]), float(row["y"])
        graph.add_node(
            r_node,
            node_type="rche_hub",
            district_code=str(row["district_code"]),
            supply=float(row["licensed_beds"]),
        )
        dists_mtr = np.hypot(mtr_coords[:, 0] - rx, mtr_coords[:, 1] - ry)
        for j in np.argsort(dists_mtr)[:2]:
            d_m = float(dists_mtr[j])
            if d_m <= 8500.0:
                graph.add_edge(r_node, mtr_ids[int(j)], weight=_access_time_minutes(d_m, cfg), mode="egress_mtr")
        dists_tpu = np.hypot(tpu_coords[:, 0] - rx, tpu_coords[:, 1] - ry)
        for t_idx in np.where(dists_tpu <= 6000.0)[0]:
            t_node = f"TPU:{tpus_gdf.iloc[int(t_idx)]['tpu_code']}"
            graph.add_edge(t_node, r_node, weight=_access_time_minutes(float(dists_tpu[t_idx]), cfg), mode="direct_walk_bus")

    return graph


def compute_e2sfca_accessibility(
    *,
    raw_dir: Path | None = None,
    reference_dir: Path | None = None,
    spatial_cfg: SpatialConfig | None = None,
) -> SpatialAccessibilityResult:
    """Run Enhanced Two-Step Floating Catchment Area (E2SFCA) over Hong Kong TPUs."""
    r_dir = raw_dir or RAW_DIR
    ref_dir = reference_dir or REFERENCE_DIR
    cfg = spatial_cfg or load_config().spatial_config
    max_cutoff = max(b.max_min for b in cfg.e2sfca_bands)

    tpus_df = pd.read_csv(ref_dir / "hk_tpu_demographics.csv", dtype={"tpu_code": str})
    facilities_df = pd.read_csv(r_dir / "ha_gopc_ehc_facilities.csv")
    rches_df = pd.read_csv(r_dir / "swd_rche_facilities.csv")
    mtr_stations_df = pd.read_csv(ref_dir / "hk_mtr_stations.csv")
    mtr_edges_df = pd.read_csv(ref_dir / "hk_mtr_edges.csv")

    tpus_gdf = _to_hk1980_gdf(tpus_df)
    facilities_gdf = _to_hk1980_gdf(facilities_df)
    rches_gdf = _to_hk1980_gdf(rches_df)
    mtr_stations_gdf = _to_hk1980_gdf(mtr_stations_df)

    graph = build_multimodal_network(
        tpus_gdf=tpus_gdf,
        facilities_gdf=facilities_gdf,
        rches_gdf=rches_gdf,
        mtr_stations_gdf=mtr_stations_gdf,
        mtr_edges_df=mtr_edges_df,
        cfg=cfg,
    )

    # Pre-compute shortest travel times from every TPU node within max_cutoff (45 min)
    tpu_nodes = [f"TPU:{code}" for code in tpus_df["tpu_code"]]
    tpu_pop_map = {
        f"TPU:{row['tpu_code']}": float(row["pop_65_plus_2026"]) for _, row in tpus_df.iterrows()
    }
    fac_nodes = [n for n, d in graph.nodes(data=True) if d.get("node_type") == "facility"]
    rche_nodes = [n for n, d in graph.nodes(data=True) if d.get("node_type") == "rche_hub"]

    tpu_shortest: dict[str, dict[str, float]] = {}
    for t_node in tpu_nodes:
        tpu_shortest[t_node] = dict(nx.single_source_dijkstra_path_length(graph, t_node, cutoff=max_cutoff, weight="weight"))

    # E2SFCA Step 1: Supply-to-weighted-demand ratio R_j for each GOPC/EHC facility and RCHE hub
    fac_ratio: dict[str, float] = {}
    for f_node in fac_nodes:
        supply = float(graph.nodes[f_node]["supply"])
        weighted_demand = 0.0
        for t_node in tpu_nodes:
            dist_min = tpu_shortest[t_node].get(f_node)
            if dist_min is not None:
                weighted_demand += tpu_pop_map[t_node] * _decay_weight(dist_min, cfg.e2sfca_bands)
        fac_ratio[f_node] = supply / weighted_demand if weighted_demand > 0 else 0.0

    rche_ratio: dict[str, float] = {}
    for r_node in rche_nodes:
        supply = float(graph.nodes[r_node]["supply"])
        weighted_demand = 0.0
        for t_node in tpu_nodes:
            dist_min = tpu_shortest[t_node].get(r_node)
            if dist_min is not None:
                weighted_demand += tpu_pop_map[t_node] * _decay_weight(dist_min, cfg.e2sfca_bands)
        rche_ratio[r_node] = (supply * 1000.0) / weighted_demand if weighted_demand > 0 else 0.0

    # Nearest MTR station walk time directly in metric HK1980 Grid
    mtr_coords = np.column_stack([mtr_stations_gdf.geometry.x.to_numpy(), mtr_stations_gdf.geometry.y.to_numpy()])
    tpu_coords = np.column_stack([tpus_gdf.geometry.x.to_numpy(), tpus_gdf.geometry.y.to_numpy()])
    mtr_names = mtr_stations_df["station_name"].tolist()

    # E2SFCA Step 2: Sum weighted ratios at each TPU i
    rows: list[dict[str, Any]] = []
    for idx, (_, tpu_row) in enumerate(tpus_df.iterrows()):
        t_node = f"TPU:{tpu_row['tpu_code']}"
        lengths = tpu_shortest[t_node]

        gopc_score = 0.0
        nearest_gopc = 45.0
        reachable_30m = 0
        for f_node in fac_nodes:
            dist_min = lengths.get(f_node)
            if dist_min is not None:
                w = _decay_weight(dist_min, cfg.e2sfca_bands)
                gopc_score += fac_ratio[f_node] * w
                if dist_min < nearest_gopc:
                    nearest_gopc = dist_min
                if dist_min <= 30.0:
                    reachable_30m += 1

        rche_score = 0.0
        for r_node in rche_nodes:
            dist_min = lengths.get(r_node)
            if dist_min is not None:
                rche_score += rche_ratio[r_node] * _decay_weight(dist_min, cfg.e2sfca_bands)

        # Nearest MTR walk/access time
        dists_m = np.hypot(mtr_coords[:, 0] - tpu_coords[idx, 0], mtr_coords[:, 1] - tpu_coords[idx, 1])
        best_m_idx = int(np.argmin(dists_m))
        nearest_mtr_min = _access_time_minutes(float(dists_m[best_m_idx]), cfg, include_mtr_boarding=False)

        rows.append(
            {
                "tpu_code": str(tpu_row["tpu_code"]),
                "district_code": str(tpu_row["district_code"]),
                "e2sfca_gopc_score": round(gopc_score, 4),
                "e2sfca_rche_score": round(rche_score, 4),
                "nearest_gopc_minutes": round(nearest_gopc, 2),
                "nearest_mtr_walk_minutes": round(nearest_mtr_min, 2),
                "nearest_mtr_station": str(mtr_names[best_m_idx]),
                "reachable_gopcs_30m": int(reachable_30m),
            }
        )

    out_df = pd.DataFrame(rows)

    # Min-max normalize GOPC (55%) + RCHE (45%) into [0, 1] composite accessibility
    def _norm(s: pd.Series) -> pd.Series:
        lo, hi = float(s.min()), float(s.max())
        if hi - lo < 1e-9:
            return pd.Series(0.5, index=s.index)
        return (s - lo) / (hi - lo)

    out_df["e2sfca_composite_norm"] = (
        0.55 * _norm(out_df["e2sfca_gopc_score"]) + 0.45 * _norm(out_df["e2sfca_rche_score"])
    ).round(4)

    out_df = out_df[
        [
            "tpu_code",
            "district_code",
            "e2sfca_gopc_score",
            "e2sfca_rche_score",
            "e2sfca_composite_norm",
            "nearest_gopc_minutes",
            "nearest_mtr_walk_minutes",
            "nearest_mtr_station",
            "reachable_gopcs_30m",
        ]
    ]

    return SpatialAccessibilityResult(
        scores_df=out_df,
        graph_nodes=graph.number_of_nodes(),
        graph_edges=graph.number_of_edges(),
        mean_nearest_gopc_min=round(float(out_df["nearest_gopc_minutes"].mean()), 2),
        mean_e2sfca_norm=round(float(out_df["e2sfca_composite_norm"].mean()), 4),
    )
