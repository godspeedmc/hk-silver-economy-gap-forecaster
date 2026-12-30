-- =============================================================================
-- Layer 02: Silver Cleaned & Harmonized Tables (Window Growth Rates + Supply)
-- =============================================================================

CREATE OR REPLACE TABLE silver_district_demographics AS
WITH dedup AS (
    SELECT DISTINCT ON (district_code, year)
        UPPER(TRIM(district_code)) AS district_code,
        TRIM(district_name) AS district_name,
        TRIM(district_name_zh) AS district_name_zh,
        TRIM(region) AS region,
        UPPER(TRIM(ha_cluster)) AS ha_cluster,
        CAST(year AS INTEGER) AS year,
        GREATEST(pop_total, 1) AS pop_total,
        GREATEST(pop_under_65, 0) AS pop_under_65,
        GREATEST(pop_65_74, 0) AS pop_65_74,
        GREATEST(pop_75_84, 0) AS pop_75_84,
        GREATEST(pop_85_plus, 0) AS pop_85_plus,
        GREATEST(pop_65_plus, 0) AS pop_65_plus,
        elderly_share_pct,
        super_aged_85_share_pct,
        median_household_income_hkd,
        data_source_type
    FROM bronze_demographics
    ORDER BY district_code, year
),
with_growth AS (
    SELECT
        d.*,
        LAG(d.pop_65_plus) OVER (PARTITION BY d.district_code ORDER BY d.year) AS prev_pop_65_plus,
        LAG(d.pop_85_plus) OVER (PARTITION BY d.district_code ORDER BY d.year) AS prev_pop_85_plus,
        FIRST_VALUE(d.pop_65_plus) OVER (
            PARTITION BY d.district_code
            ORDER BY CASE WHEN d.year = 2026 THEN 0 ELSE 1 END, d.year
        ) AS base_2026_pop_65_plus,
        FIRST_VALUE(d.pop_85_plus) OVER (
            PARTITION BY d.district_code
            ORDER BY CASE WHEN d.year = 2026 THEN 0 ELSE 1 END, d.year
        ) AS base_2026_pop_85_plus
    FROM dedup d
)
SELECT
    district_code,
    district_name,
    district_name_zh,
    region,
    ha_cluster,
    year,
    pop_total,
    pop_under_65,
    pop_65_74,
    pop_75_84,
    pop_85_plus,
    pop_65_plus,
    ROUND(100.0 * pop_65_plus / pop_total, 2) AS elderly_share_pct,
    ROUND(100.0 * pop_85_plus / pop_total, 2) AS super_aged_85_share_pct,
    ROUND(100.0 * pop_85_plus / NULLIF(pop_65_plus, 0), 2) AS super_aged_of_elderly_pct,
    ROUND(
        100.0 * (pop_65_plus - prev_pop_65_plus) / NULLIF(prev_pop_65_plus, 0),
        2
    ) AS yoy_65_plus_growth_pct,
    ROUND(
        100.0 * (pop_85_plus - prev_pop_85_plus) / NULLIF(prev_pop_85_plus, 0),
        2
    ) AS yoy_85_plus_growth_pct,
    ROUND(
        100.0 * (pop_65_plus - base_2026_pop_65_plus) / NULLIF(base_2026_pop_65_plus, 0),
        2
    ) AS cumulative_65_growth_vs_2026_pct,
    ROUND(
        100.0 * (pop_85_plus - base_2026_pop_85_plus) / NULLIF(base_2026_pop_85_plus, 0),
        2
    ) AS cumulative_85_growth_vs_2026_pct,
    median_household_income_hkd,
    data_source_type
FROM with_growth;


CREATE OR REPLACE TABLE silver_facilities_clean AS
SELECT DISTINCT ON (facility_id)
    TRIM(facility_id) AS facility_id,
    TRIM(facility_name) AS facility_name,
    UPPER(TRIM(facility_type)) AS facility_type,
    UPPER(TRIM(district_code)) AS district_code,
    UPPER(TRIM(ha_cluster)) AS ha_cluster,
    lat,
    lon,
    GREATEST(daily_quota_slots, 1) AS daily_quota_slots,
    GREATEST(annual_quota_visits, 1) AS annual_quota_visits,
    evening_weekend_clinic,
    data_source_type
FROM bronze_facilities
WHERE lat BETWEEN 22.15 AND 22.58
  AND lon BETWEEN 113.82 AND 114.44
ORDER BY facility_id;


CREATE OR REPLACE TABLE silver_district_primary_care_supply AS
SELECT
    district_code,
    COUNT(*) FILTER (WHERE facility_type = 'HA_GOPC') AS gopc_clinic_count,
    COUNT(*) FILTER (WHERE facility_type = 'DH_EHC') AS ehc_centre_count,
    COUNT(*) FILTER (WHERE evening_weekend_clinic) AS evening_clinic_count,
    SUM(daily_quota_slots) AS base_daily_quota_slots,
    SUM(annual_quota_visits) AS base_annual_quota_visits
FROM silver_facilities_clean
GROUP BY district_code;


CREATE OR REPLACE TABLE silver_rches_clean AS
SELECT DISTINCT ON (rche_id)
    TRIM(rche_id) AS rche_id,
    TRIM(home_name) AS home_name,
    UPPER(TRIM(district_code)) AS district_code,
    TRIM(operator_type) AS operator_type,
    TRIM(care_tier) AS care_tier,
    lat,
    lon,
    GREATEST(licensed_beds, 1) AS licensed_beds,
    LEAST(GREATEST(subsidized_beds, 0), licensed_beds) AS subsidized_beds,
    LEAST(GREATEST(occupancy_rate, 0.50), 1.00) AS occupancy_rate,
    data_source_type
FROM bronze_rches
WHERE lat BETWEEN 22.15 AND 22.58
  AND lon BETWEEN 113.82 AND 114.44
ORDER BY rche_id;


CREATE OR REPLACE TABLE silver_district_rche_supply AS
SELECT
    district_code,
    COUNT(*) AS rche_home_count,
    SUM(licensed_beds) AS base_rche_licensed_beds,
    SUM(subsidized_beds) AS base_rche_subsidized_beds,
    SUM(licensed_beds) FILTER (WHERE care_tier = 'high_acuity_nursing') AS base_high_acuity_beds,
    ROUND(SUM(licensed_beds * occupancy_rate) / NULLIF(SUM(licensed_beds), 0), 4) AS weighted_occupancy_rate
FROM silver_rches_clean
GROUP BY district_code;


CREATE OR REPLACE TABLE silver_scenario_projections AS
WITH horizon AS (
    SELECT *
    FROM silver_district_demographics
    WHERE year BETWEEN 2026 AND 2031
),
base_2026 AS (
    SELECT
        district_code,
        pop_65_plus AS b_65,
        pop_85_plus AS b_85
    FROM silver_district_demographics
    WHERE year = 2026
)
SELECT
    h.district_code,
    h.district_name,
    h.district_name_zh,
    h.region,
    h.ha_cluster,
    h.year,
    (h.year - 2026) AS years_from_base,
    s.scenario_id,
    s.scenario_label,
    h.pop_total,
    h.pop_under_65,
    -- Scenario-adjusted elderly cohorts (amplifying or moderating growth above 2026 baseline)
    CAST(ROUND(
        b.b_65 + (h.pop_65_plus - b.b_65) * s.pop_65_growth_multiplier
    ) AS INTEGER) AS scen_pop_65_plus,
    CAST(ROUND(
        b.b_85 + (h.pop_85_plus - b.b_85) * s.pop_85_growth_multiplier
    ) AS INTEGER) AS scen_pop_85_plus,
    h.pop_65_74,
    h.pop_75_84,
    h.elderly_share_pct,
    h.super_aged_85_share_pct,
    h.yoy_65_plus_growth_pct,
    h.yoy_85_plus_growth_pct,
    h.median_household_income_hkd,
    -- Primary care public visit demand (HK HA GOPC + DH EHC share: ~30% under-65 acute, ~50% 65+ chronic follow-ups)
    ROUND(
        (
            0.30 * h.pop_under_65 * 0.42
            + 0.50 * (
                h.pop_65_74 * 3.10
                + h.pop_75_84 * 4.85
                + (b.b_85 + (h.pop_85_plus - b.b_85) * s.pop_85_growth_multiplier)
                  * 6.40 * s.acuity_85_visit_multiplier
            )
        ) * (1.0 - s.private_diversion_relief * LEAST(1.0, (h.year - 2025) / 5.0)),
        0
    ) AS projected_public_visits_demand,
    -- Supply growth path for GOPC + EHC annual quotas
    ROUND(
        pc.base_annual_quota_visits * POWER(1.0 + s.gopc_quota_annual_growth, h.year - 2026),
        0
    ) AS projected_annual_quota_supply,
    pc.gopc_clinic_count,
    pc.ehc_centre_count,
    pc.evening_clinic_count,
    -- RCHE residential care bed demand (beds per 1,000 by age cohort)
    ROUND(
        (
            h.pop_65_74 * 11.5
            + h.pop_75_84 * 48.0
            + (b.b_85 + (h.pop_85_plus - b.b_85) * s.pop_85_growth_multiplier)
              * 185.0 * s.acuity_85_bed_multiplier
        ) / 1000.0,
        0
    ) AS projected_rche_bed_demand,
    -- Supply growth path for SWD licensed RCHE beds
    ROUND(
        rc.base_rche_licensed_beds * POWER(1.0 + s.rche_bed_annual_growth, h.year - 2026),
        0
    ) AS projected_rche_bed_supply,
    rc.rche_home_count,
    rc.base_rche_subsidized_beds,
    rc.weighted_occupancy_rate
FROM horizon h
JOIN base_2026 b ON h.district_code = b.district_code
CROSS JOIN bronze_scenarios s
JOIN silver_district_primary_care_supply pc ON h.district_code = pc.district_code
JOIN silver_district_rche_supply rc ON h.district_code = rc.district_code;
