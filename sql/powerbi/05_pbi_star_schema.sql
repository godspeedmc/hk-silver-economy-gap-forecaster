-- =============================================================================
-- Layer 05: Power BI Kimball Star Schema Views
-- Ready-to-export dimensions and facts for Power BI Desktop / Fabric import
-- =============================================================================

CREATE OR REPLACE TABLE pbi_dim_district AS
SELECT
    m.district_code,
    m.district_name,
    m.district_name_zh,
    m.region,
    m.ha_cluster,
    m.lat,
    m.lon,
    m.area_km2,
    m.median_household_income_hkd,
    pc.gopc_clinic_count,
    pc.ehc_centre_count,
    pc.evening_clinic_count,
    pc.base_annual_quota_visits,
    rc.rche_home_count,
    rc.base_rche_licensed_beds,
    rc.base_rche_subsidized_beds
FROM bronze_district_meta m
JOIN silver_district_primary_care_supply pc ON m.district_code = pc.district_code
JOIN silver_district_rche_supply rc ON m.district_code = rc.district_code
ORDER BY m.district_code;


CREATE OR REPLACE TABLE pbi_dim_scenario AS
SELECT
    scenario_id,
    scenario_label,
    description,
    pop_65_growth_multiplier,
    pop_85_growth_multiplier,
    acuity_85_visit_multiplier,
    acuity_85_bed_multiplier,
    gopc_quota_annual_growth,
    rche_bed_annual_growth,
    private_diversion_relief
FROM bronze_scenarios
ORDER BY scenario_id;


CREATE OR REPLACE TABLE pbi_dim_year AS
SELECT DISTINCT
    year,
    (year - 2026) AS forecast_horizon_step,
    CASE WHEN year <= 2026 THEN 'Base' ELSE 'Forecast' END AS period_type
FROM gold_district_capacity_gap
ORDER BY year;


CREATE OR REPLACE TABLE pbi_dim_facility AS
SELECT
    facility_id,
    facility_name,
    facility_type,
    district_code,
    ha_cluster,
    lat,
    lon,
    daily_quota_slots,
    annual_quota_visits,
    evening_weekend_clinic,
    data_source_type
FROM silver_facilities_clean
ORDER BY district_code, facility_id;


CREATE OR REPLACE TABLE pbi_dim_tpu AS
SELECT
    tpu_code,
    tpu_name,
    district_code,
    district_name,
    region,
    ha_cluster,
    lat,
    lon,
    median_household_income_hkd,
    existing_private_gp_clinics,
    nearest_mtr_station,
    cluster_id,
    cluster_tier,
    is_spatial_outlier
FROM gold_tpu_clinic_opportunity
ORDER BY tpu_code;


CREATE OR REPLACE TABLE pbi_fact_district_gap_forecast AS
SELECT
    district_code,
    ha_cluster,
    year,
    scenario_id,
    pop_total,
    scen_pop_65_plus AS pop_65_plus,
    scen_pop_85_plus AS pop_85_plus,
    elderly_share_pct,
    super_aged_85_share_pct,
    yoy_65_plus_growth_pct,
    yoy_85_plus_growth_pct,
    projected_public_visits_demand,
    projected_annual_quota_supply,
    quota_utilization_pct,
    primary_care_gap_visits,
    rolling_3yr_visit_deficit,
    cumulative_visit_deficit,
    projected_rche_bed_demand,
    projected_rche_bed_supply,
    bed_utilization_pct,
    rche_bed_deficit,
    rolling_3yr_bed_year_deficit,
    cumulative_bed_year_deficit,
    rche_beds_per_10k_elderly,
    gopc_quota_per_elderly,
    district_e2sfca_norm,
    avg_nearest_gopc_minutes,
    demand_gap_index,
    gap_rank,
    gap_percentile,
    yoy_rank_movement,
    ha_cluster_avg_gap_index,
    gap_vs_cluster_delta,
    severity_tier
FROM gold_district_capacity_gap;


CREATE OR REPLACE TABLE pbi_fact_tpu_site_opportunity AS
SELECT
    tpu_code,
    district_code,
    pop_total_2026,
    pop_65_plus_2026,
    pop_85_plus_2026,
    pop_65_plus_2031,
    pop_85_plus_2031,
    elderly_share_2026_pct,
    super_aged_85_share_2026_pct,
    elderly_5yr_growth_pct,
    elderly_per_private_gp_2031,
    e2sfca_gopc_score,
    e2sfca_rche_score,
    e2sfca_composite_norm,
    nearest_gopc_minutes,
    nearest_mtr_walk_minutes,
    reachable_gopcs_30m,
    district_gap_index_2026,
    district_gap_index_2031,
    est_unmet_visits_2031,
    capturable_private_visits_2031,
    est_annual_clinic_revenue_hkd_m,
    recommended_new_clinics,
    insurer_network_pressure_score,
    site_opportunity_score,
    site_priority_rank,
    district_tpu_rank
FROM gold_tpu_clinic_opportunity;
