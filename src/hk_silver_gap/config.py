"""Configuration loader and strongly-typed Pydantic models for hk-silver-gap."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = REPO_ROOT / "config" / "hk_healthcare_topology.yaml"
DATA_DIR = REPO_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
REFERENCE_DIR = DATA_DIR / "reference"
WAREHOUSE_DIR = DATA_DIR / "warehouse"
DB_PATH = WAREHOUSE_DIR / "hk_silver_gap.duckdb"
SQL_DIR = REPO_ROOT / "sql"
EXPORTS_DIR = REPO_ROOT / "exports"
PBI_DIR = EXPORTS_DIR / "powerbi"
DOCS_DATA_DIR = REPO_ROOT / "docs" / "data"


class ForecastHorizonConfig(BaseModel):
    base_year: int = 2026
    end_year: int = 2031
    historical_years: list[int] = Field(default_factory=lambda: [2024, 2025])

    @property
    def all_years(self) -> list[int]:
        return sorted(set(self.historical_years) | set(range(self.base_year, self.end_year + 1)))

    @property
    def forecast_years(self) -> list[int]:
        return list(range(self.base_year, self.end_year + 1))


class PrivateClinicEconomics(BaseModel):
    gp_visit_fee_hkd: float = 480.0
    chronic_followup_fee_hkd: float = 680.0
    ehv_annual_voucher_hkd: float = 2000.0
    target_clinic_annual_capacity_visits: float = 28000.0
    private_capture_rate_of_unmet_demand: float = 0.38


class DemandBenchmarks(BaseModel):
    gopc_visits_per_capita: dict[str, float]
    public_primary_care_share: float = 0.34
    rche_beds_per_1000: dict[str, float]
    private_clinic_economics: PrivateClinicEconomics = Field(default_factory=PrivateClinicEconomics)


class ScenarioConfig(BaseModel):
    label: str
    description: str
    pop_65_growth_multiplier: float = 1.0
    pop_85_growth_multiplier: float = 1.0
    acuity_85_visit_multiplier: float = 1.0
    acuity_85_bed_multiplier: float = 1.0
    gopc_quota_annual_growth: float = 0.005
    rche_bed_annual_growth: float = 0.006
    private_diversion_relief: float = 0.0


class CatchmentBand(BaseModel):
    max_min: float
    weight: float


class SpatialConfig(BaseModel):
    walk_speed_kmh: float = 4.5
    feeder_bus_speed_kmh: float = 16.0
    mtr_speed_kmh: float = 38.0
    mtr_boarding_penalty_min: float = 4.5
    mtr_transfer_penalty_min: float = 4.0
    e2sfca_bands: list[CatchmentBand]
    kmeans_clusters: int = 4
    random_state: int = 42


class DistrictConfig(BaseModel):
    code: str
    name: str
    name_zh: str
    region: str
    ha_cluster: str
    lat: float
    lon: float
    area_km2: float
    pop_2024: int
    share_65_2024: float
    share_85_2024: float
    cagr_total: float
    cagr_65_plus: float
    cagr_85_plus: float
    gopc_count: int
    ehc_count: int
    rche_beds_2024: int
    median_household_income_hkd: int


class TopologyConfig(BaseModel):
    forecast_horizon: ForecastHorizonConfig
    demand_benchmarks: DemandBenchmarks
    scenarios: dict[str, ScenarioConfig]
    spatial_config: SpatialConfig
    districts: list[DistrictConfig]

    def district_map(self) -> dict[str, DistrictConfig]:
        return {d.code: d for d in self.districts}


def load_config(path: Path | None = None) -> TopologyConfig:
    """Load and validate the Hong Kong healthcare topology YAML configuration."""
    target = path or CONFIG_PATH
    raw: dict[str, Any] = yaml.safe_load(target.read_text(encoding="utf-8"))
    return TopologyConfig.model_validate(raw)


def ensure_directories() -> None:
    """Create standard repository data and export directories if missing."""
    for directory in (RAW_DIR, REFERENCE_DIR, WAREHOUSE_DIR, PBI_DIR, DOCS_DATA_DIR):
        directory.mkdir(parents=True, exist_ok=True)
