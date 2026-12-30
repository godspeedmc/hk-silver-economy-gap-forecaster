# Power BI Kimball Star Schema & Executive DAX Guide

This repository exports a ready-to-import Kimball Star Schema (`exports/powerbi/*.parquet` and `*.csv`) built directly from DuckDB (`sql/powerbi/05_pbi_star_schema.sql`).

## Star Schema Model

```mermaid
erDiagram
    pbi_dim_district ||--o{ pbi_fact_district_gap_forecast : "district_code (1:*)"
    pbi_dim_scenario ||--o{ pbi_fact_district_gap_forecast : "scenario_id (1:*)"
    pbi_dim_year ||--o{ pbi_fact_district_gap_forecast : "year (1:*)"
    pbi_dim_district ||--o{ pbi_dim_facility : "district_code (1:*)"
    pbi_dim_district ||--o{ pbi_dim_tpu : "district_code (1:*)"
    pbi_dim_tpu ||--|| pbi_fact_tpu_site_opportunity : "tpu_code (1:1)"
    pbi_dim_district ||--o{ pbi_fact_tpu_site_opportunity : "district_code (1:*)"
```

## Exported Tables (`make export-pbi`)

| Table | Type | Grain | Key Fields |
| :--- | :--- | :--- | :--- |
| `pbi_dim_district` | Dimension | 18 HK Districts | `district_code`, `district_name`, `district_name_zh`, `ha_cluster`, `base_rche_licensed_beds` |
| `pbi_dim_scenario` | Dimension | 3 Scenarios | `scenario_id`, `scenario_label`, multipliers & growth parameters |
| `pbi_dim_year` | Dimension | 2026–2031 | `year`, `forecast_horizon_step`, `period_type` |
| `pbi_dim_facility` | Dimension | 74 GOPCs + 18 EHCs | `facility_id`, `facility_type`, `lat`, `lon`, `annual_quota_visits` |
| `pbi_dim_tpu` | Dimension | 91 TPUs | `tpu_code`, `tpu_name`, `cluster_tier`, `nearest_mtr_station`, `is_spatial_outlier` |
| `pbi_fact_district_gap_forecast` | Fact | District × Year × Scenario (324 rows) | `demand_gap_index`, `gap_rank`, `primary_care_gap_visits`, `rche_bed_deficit`, rolling 3-yr & cumulative deficits |
| `pbi_fact_tpu_site_opportunity` | Fact | TPU (91 rows) | `e2sfca_composite_norm`, `site_opportunity_score`, `est_annual_clinic_revenue_hkd_m`, `insurer_network_pressure_score` |

---

## Executive DAX Measures

```dax
-- 1. Total Projected RCHE Bed Deficit (positive shortfall only)
Total RCHE Bed Deficit =
SUMX(
    pbi_fact_district_gap_forecast,
    MAX(0, pbi_fact_district_gap_forecast[rche_bed_deficit])
)

-- 2. Total Unmet Public Primary-Care Visits
Total Primary Care Visit Deficit =
SUMX(
    pbi_fact_district_gap_forecast,
    MAX(0, pbi_fact_district_gap_forecast[primary_care_gap_visits])
)

-- 3. Elderly-Weighted Healthcare Demand-Gap Index
Weighted Demand-Gap Index =
DIVIDE(
    SUMX(
        pbi_fact_district_gap_forecast,
        pbi_fact_district_gap_forecast[demand_gap_index] * pbi_fact_district_gap_forecast[pop_65_plus]
    ),
    SUM(pbi_fact_district_gap_forecast[pop_65_plus])
)

-- 4. Count of Critical-Tier Districts (Index >= 68)
Critical District Count =
CALCULATE(
    DISTINCTCOUNT(pbi_fact_district_gap_forecast[district_code]),
    pbi_fact_district_gap_forecast[severity_tier] = "Critical"
)

-- 5. Dynamic District Deficit Rank (respects Scenario & Year slicers)
District Deficit Rank =
RANKX(
    ALLSELECTED(pbi_dim_district[district_name]),
    [Weighted Demand-Gap Index],
    ,
    DESC,
    DENSE
)

-- 6. Super-Aged 85+ Share of Elderly (%)
Super-Aged 85+ Share of 65+ =
DIVIDE(
    SUM(pbi_fact_district_gap_forecast[pop_85_plus]),
    SUM(pbi_fact_district_gap_forecast[pop_65_plus])
)

-- 7. Scenario Variance vs. Baseline (RCHE Bed Deficit)
Bed Deficit vs Baseline =
VAR SelectedDeficit = [Total RCHE Bed Deficit]
VAR BaselineDeficit =
    CALCULATE(
        [Total RCHE Bed Deficit],
        pbi_dim_scenario[scenario_id] = "baseline"
    )
RETURN SelectedDeficit - BaselineDeficit

-- 8. Private Clinic Expansion Revenue Opportunity (HK$M, Top Tier TPUs)
Prime TPU Revenue Opportunity (HK$M) =
CALCULATE(
    SUM(pbi_fact_tpu_site_opportunity[est_annual_clinic_revenue_hkd_m]),
    pbi_dim_tpu[cluster_tier] = "Tier 1: Prime Private Clinic Hub"
)

-- 9. Recommended New Private Clinics (28k visits/yr benchmark)
Recommended New Private Clinics =
SUM(pbi_fact_tpu_site_opportunity[recommended_new_clinics])

-- 10. Insurer Network Adequacy Exposure (65+ residents in high-pressure TPUs)
High-Pressure Insurer Catchment (65+) =
CALCULATE(
    SUM(pbi_fact_tpu_site_opportunity[pop_65_plus_2031]),
    pbi_fact_tpu_site_opportunity[insurer_network_pressure_score] >= 65
)
```
