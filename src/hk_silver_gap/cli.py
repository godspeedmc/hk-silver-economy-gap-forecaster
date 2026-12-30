"""Click CLI entrypoint for hk-silver-gap end-to-end analytics pipeline."""

from __future__ import annotations

import click

from hk_silver_gap.export.pages_export import export_pages_json
from hk_silver_gap.export.pbi_export import export_powerbi_tables
from hk_silver_gap.forecast.scenario_engine import run_forecast_summary
from hk_silver_gap.ingest.bootstrap import run_bootstrap
from hk_silver_gap.ingest.sources import ingest_all_sources
from hk_silver_gap.spatial.tpu_clustering import run_spatial_pipeline
from hk_silver_gap.warehouse.duckdb_runner import build_warehouse


@click.group()
def cli() -> None:
    """HK Healthcare & Elderly Care Capacity Gap Forecaster ('Silver Economy') CLI."""


@cli.command()
@click.option("--seed", default=42, show_default=True, help="Random seed for calibrated snapshot bootstrap.")
def bootstrap(seed: int) -> None:
    """Generate deterministic pinned HK open-data snapshots (C&SD, HA GOPC/EHC, SWD RCHE, TPU, MTR)."""
    counts = run_bootstrap(seed=seed)
    click.echo("Bootstrap complete:")
    for k, v in counts.items():
        click.echo(f"  - {k}: {v}")


@cli.command()
@click.option(
    "--source",
    default="all",
    type=click.Choice(["all", "csd_demographics", "ha_gopc", "swd_rche"]),
    show_default=True,
    help="Target HK open-data source to fetch (with pinned snapshot fallback).",
)
@click.option("--offline", is_flag=True, help="Skip live HTTP calls and validate pinned local snapshots only.")
def ingest(source: str, offline: bool) -> None:
    """Poll DATA.GOV.HK / C&SD / HA / SWD endpoints with graceful fallback to pinned snapshots."""
    results = ingest_all_sources(source=source, allow_live=not offline)
    for res in results:
        click.echo(f"[{res.status}] {res.source_key}: {res.message}")


@cli.command()
def transform() -> None:
    """Run DuckDB Bronze -> Silver -> Gold -> Power BI Star Schema SQL transformations & DQ checks."""
    summary = build_warehouse()
    click.echo(f"Warehouse built at {summary.db_path}")
    click.echo(
        f"  Bronze: demographics={summary.bronze_demographics_rows}, "
        f"facilities={summary.bronze_facilities_rows}, rches={summary.bronze_rches_rows}"
    )
    click.echo(f"  Gold: capacity_gap={summary.gold_gap_rows}, tpu_opportunity={summary.gold_tpu_rows}")
    click.echo(f"  DQ Checks Passed ({len(summary.dq_checks_passed)}): {', '.join(summary.dq_checks_passed)}")


@cli.command()
def spatial() -> None:
    """Compute GeoPandas + NetworkX multi-modal E2SFCA accessibility & K-Means/DBSCAN TPU clusters."""
    _, summary = run_spatial_pipeline(update_warehouse=True)
    click.echo(
        f"Spatial E2SFCA & clustering complete: {summary.tpu_count} TPUs, "
        f"k={summary.n_clusters}, silhouette={summary.silhouette:.4f}, "
        f"outliers={summary.spatial_outlier_count}"
    )
    for tier, cnt in summary.tier_counts.items():
        click.echo(f"  - {tier}: {cnt} TPUs")


@cli.command()
def forecast() -> None:
    """Generate 2026-2031 3-scenario capacity gap forecasts & executive sensitivity artifact."""
    artifact = run_forecast_summary()
    click.echo(f"Forecast summary written to {artifact.artifact_path}")
    click.echo(f"  Scenarios evaluated: {artifact.scenario_count}")
    click.echo(f"  2031 #1 Deficit District (Baseline): {artifact.top_deficit_district_2031}")
    click.echo(f"  2031 HK RCHE Bed Deficit (Baseline): {artifact.hk_total_rche_bed_deficit_2031_baseline:,}")
    click.echo(f"  2031 HK Primary-Care Visit Deficit (Baseline): {artifact.hk_total_visit_deficit_2031_baseline:,}")
    click.echo(f"  #1 Private Clinic Expansion TPU: {artifact.top_tpu_opportunity}")


@cli.command("export-pbi")
def export_pbi() -> None:
    """Export Power BI Kimball Star Schema tables to exports/powerbi/ (CSV & Parquet)."""
    counts = export_powerbi_tables()
    click.echo("Power BI Star Schema exported:")
    for table, cnt in counts.items():
        click.echo(f"  - {table}: {cnt} rows")


@cli.command("export-pages")
def export_pages() -> None:
    """Export static dashboard data payload to docs/data/latest.json for GitHub Pages."""
    out = export_pages_json()
    click.echo(f"GitHub Pages payload written to {out}")


if __name__ == "__main__":
    cli()
