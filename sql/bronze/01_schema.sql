-- =============================================================================
-- Layer 01: Bronze Schema (Raw Hong Kong Open Data & Spatial Staging Tables)
-- =============================================================================

CREATE TABLE IF NOT EXISTS bronze_demographics (
    district_code VARCHAR NOT NULL,
    district_name VARCHAR NOT NULL,
    district_name_zh VARCHAR,
    region VARCHAR NOT NULL,
    ha_cluster VARCHAR NOT NULL,
    year INTEGER NOT NULL,
    pop_total INTEGER NOT NULL,
    pop_under_65 INTEGER NOT NULL,
    pop_65_74 INTEGER NOT NULL,
    pop_75_84 INTEGER NOT NULL,
    pop_85_plus INTEGER NOT NULL,
    pop_65_plus INTEGER NOT NULL,
    elderly_share_pct DOUBLE NOT NULL,
    super_aged_85_share_pct DOUBLE NOT NULL,
    median_household_income_hkd INTEGER NOT NULL,
    data_source_type VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS bronze_facilities (
    facility_id VARCHAR NOT NULL,
    facility_name VARCHAR NOT NULL,
    facility_type VARCHAR NOT NULL,
    district_code VARCHAR NOT NULL,
    ha_cluster VARCHAR NOT NULL,
    lat DOUBLE NOT NULL,
    lon DOUBLE NOT NULL,
    daily_quota_slots INTEGER NOT NULL,
    annual_quota_visits INTEGER NOT NULL,
    evening_weekend_clinic BOOLEAN NOT NULL,
    data_source_type VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS bronze_rches (
    rche_id VARCHAR NOT NULL,
    home_name VARCHAR NOT NULL,
    district_code VARCHAR NOT NULL,
    operator_type VARCHAR NOT NULL,
    care_tier VARCHAR NOT NULL,
    lat DOUBLE NOT NULL,
    lon DOUBLE NOT NULL,
    licensed_beds INTEGER NOT NULL,
    subsidized_beds INTEGER NOT NULL,
    occupancy_rate DOUBLE NOT NULL,
    data_source_type VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS bronze_tpus (
    tpu_code VARCHAR NOT NULL,
    tpu_name VARCHAR NOT NULL,
    district_code VARCHAR NOT NULL,
    district_name VARCHAR NOT NULL,
    region VARCHAR NOT NULL,
    ha_cluster VARCHAR NOT NULL,
    lat DOUBLE NOT NULL,
    lon DOUBLE NOT NULL,
    pop_total_2026 INTEGER NOT NULL,
    pop_65_plus_2026 INTEGER NOT NULL,
    pop_85_plus_2026 INTEGER NOT NULL,
    pop_65_plus_2031 INTEGER NOT NULL,
    pop_85_plus_2031 INTEGER NOT NULL,
    elderly_share_2026_pct DOUBLE NOT NULL,
    super_aged_85_share_2026_pct DOUBLE NOT NULL,
    elderly_5yr_growth_pct DOUBLE NOT NULL,
    median_household_income_hkd INTEGER NOT NULL,
    existing_private_gp_clinics INTEGER NOT NULL,
    data_source_type VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS bronze_mtr_stations (
    station_id VARCHAR NOT NULL,
    station_name VARCHAR NOT NULL,
    lines VARCHAR NOT NULL,
    district_code VARCHAR NOT NULL,
    lat DOUBLE NOT NULL,
    lon DOUBLE NOT NULL,
    is_interchange BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS bronze_mtr_edges (
    from_station VARCHAR NOT NULL,
    to_station VARCHAR NOT NULL,
    line_code VARCHAR NOT NULL,
    travel_minutes DOUBLE NOT NULL
);

CREATE TABLE IF NOT EXISTS bronze_scenarios (
    scenario_id VARCHAR NOT NULL,
    scenario_label VARCHAR NOT NULL,
    description VARCHAR NOT NULL,
    pop_65_growth_multiplier DOUBLE NOT NULL,
    pop_85_growth_multiplier DOUBLE NOT NULL,
    acuity_85_visit_multiplier DOUBLE NOT NULL,
    acuity_85_bed_multiplier DOUBLE NOT NULL,
    gopc_quota_annual_growth DOUBLE NOT NULL,
    rche_bed_annual_growth DOUBLE NOT NULL,
    private_diversion_relief DOUBLE NOT NULL
);

CREATE TABLE IF NOT EXISTS bronze_district_meta (
    district_code VARCHAR NOT NULL,
    district_name VARCHAR NOT NULL,
    district_name_zh VARCHAR NOT NULL,
    region VARCHAR NOT NULL,
    ha_cluster VARCHAR NOT NULL,
    lat DOUBLE NOT NULL,
    lon DOUBLE NOT NULL,
    area_km2 DOUBLE NOT NULL,
    median_household_income_hkd INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bronze_tpu_spatial_scores (
    tpu_code VARCHAR NOT NULL,
    district_code VARCHAR NOT NULL,
    e2sfca_gopc_score DOUBLE NOT NULL,
    e2sfca_rche_score DOUBLE NOT NULL,
    e2sfca_composite_norm DOUBLE NOT NULL,
    nearest_gopc_minutes DOUBLE NOT NULL,
    nearest_mtr_walk_minutes DOUBLE NOT NULL,
    nearest_mtr_station VARCHAR NOT NULL,
    reachable_gopcs_30m INTEGER NOT NULL,
    cluster_id INTEGER NOT NULL,
    cluster_tier VARCHAR NOT NULL,
    is_spatial_outlier BOOLEAN NOT NULL
);
