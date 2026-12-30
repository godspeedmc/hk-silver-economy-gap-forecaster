-- =============================================================================
-- Layer 04: Gold TPU Private Clinic Site-Selection & Insurer Adequacy Mart
-- Joins GeoPandas/NetworkX E2SFCA scores & K-Means TPU clusters with 2026-2031
-- district demand-gap projections for private medical groups & health insurers.
-- =============================================================================

CREATE OR REPLACE TABLE gold_tpu_clinic_opportunity AS
WITH dist_2026 AS (
    SELECT
        district_code,
        demand_gap_index AS district_gap_index_2026,
        quota_utilization_pct AS district_quota_util_2026,
        rche_bed_deficit AS district_bed_deficit_2026
    FROM gold_district_capacity_gap
    WHERE scenario_id = 'baseline' AND year = 2026
),
dist_2031 AS (
    SELECT
        district_code,
        demand_gap_index AS district_gap_index_2031,
        quota_utilization_pct AS district_quota_util_2031,
        primary_care_gap_visits AS district_visit_gap_2031,
        rche_bed_deficit AS district_bed_deficit_2031,
        severity_tier AS district_severity_2031
    FROM gold_district_capacity_gap
    WHERE scenario_id = 'baseline' AND year = 2031
),
tpu_shares AS (
    SELECT
        t.*,
        CAST(t.pop_65_plus_2031 AS DOUBLE) / NULLIF(
            SUM(t.pop_65_plus_2031) OVER (PARTITION BY t.district_code), 0
        ) AS district_elderly_share_2031
    FROM bronze_tpus t
),
joined AS (
    SELECT
        t.tpu_code,
        t.tpu_name,
        t.district_code,
        t.district_name,
        t.region,
        t.ha_cluster,
        t.lat,
        t.lon,
        t.pop_total_2026,
        t.pop_65_plus_2026,
        t.pop_85_plus_2026,
        t.pop_65_plus_2031,
        t.pop_85_plus_2031,
        t.elderly_share_2026_pct,
        t.super_aged_85_share_2026_pct,
        t.elderly_5yr_growth_pct,
        t.median_household_income_hkd,
        t.existing_private_gp_clinics,
        ROUND(t.pop_65_plus_2031 / NULLIF(t.existing_private_gp_clinics, 0), 0)
            AS elderly_per_private_gp_2031,
        COALESCE(sp.e2sfca_gopc_score, 0.0) AS e2sfca_gopc_score,
        COALESCE(sp.e2sfca_rche_score, 0.0) AS e2sfca_rche_score,
        COALESCE(sp.e2sfca_composite_norm, 0.5) AS e2sfca_composite_norm,
        COALESCE(sp.nearest_gopc_minutes, 18.0) AS nearest_gopc_minutes,
        COALESCE(sp.nearest_mtr_walk_minutes, 12.0) AS nearest_mtr_walk_minutes,
        COALESCE(sp.nearest_mtr_station, 'N/A') AS nearest_mtr_station,
        COALESCE(sp.reachable_gopcs_30m, 1) AS reachable_gopcs_30m,
        COALESCE(sp.cluster_id, 0) AS cluster_id,
        COALESCE(sp.cluster_tier, 'Unclustered') AS cluster_tier,
        COALESCE(sp.is_spatial_outlier, FALSE) AS is_spatial_outlier,
        d26.district_gap_index_2026,
        d31.district_gap_index_2031,
        d31.district_severity_2031,
        -- Allocate district unmet visits to TPU weighted by elderly share and inverse accessibility
        CAST(ROUND(
            GREATEST(d31.district_visit_gap_2031, 0)
            * t.district_elderly_share_2031
            * (1.35 - 0.70 * COALESCE(sp.e2sfca_composite_norm, 0.5)),
            0
        ) AS BIGINT) AS est_unmet_visits_2031,
        -- Private medical group capturable annual outpatient visits (38% capture of unmet + EHV utilization)
        CAST(ROUND(
            GREATEST(d31.district_visit_gap_2031, 0)
            * t.district_elderly_share_2031
            * (1.35 - 0.70 * COALESCE(sp.e2sfca_composite_norm, 0.5))
            * 0.38
            + t.pop_65_plus_2031 * 0.45,
            0
        ) AS BIGINT) AS capturable_private_visits_2031
    FROM tpu_shares t
    LEFT JOIN bronze_tpu_spatial_scores sp ON t.tpu_code = sp.tpu_code
    JOIN dist_2026 d26 ON t.district_code = d26.district_code
    JOIN dist_2031 d31 ON t.district_code = d31.district_code
),
scored AS (
    SELECT
        j.*,
        -- Blended private GP + chronic management fee ~ HK$560/visit -> annual revenue in HK$M
        ROUND(j.capturable_private_visits_2031 * 560.0 / 1000000.0, 2) AS est_annual_clinic_revenue_hkd_m,
        -- Recommended new private clinic equivalents (28,000 annual visits per clinic)
        ROUND(j.capturable_private_visits_2031 / 28000.0, 2) AS recommended_new_clinics,
        -- Insurer network adequacy risk (0-100): high elderly volume + poor access + growing 85+
        ROUND(
            LEAST(100.0, GREATEST(0.0,
                0.35 * j.district_gap_index_2031
                + 0.30 * (1.0 - j.e2sfca_composite_norm) * 100.0
                + 0.20 * LEAST(100.0, j.elderly_5yr_growth_pct * 3.0)
                + 0.15 * LEAST(100.0, j.nearest_gopc_minutes * 2.5)
            )),
            2
        ) AS insurer_network_pressure_score,
        -- Private clinic site-selection opportunity score (0-100)
        ROUND(
            LEAST(100.0, GREATEST(0.0,
                0.30 * LEAST(100.0, j.pop_65_plus_2031 / 380.0)
                + 0.25 * (1.0 - j.e2sfca_composite_norm) * 100.0
                + 0.20 * j.district_gap_index_2031
                + 0.15 * LEAST(100.0, j.elderly_per_private_gp_2031 / 85.0)
                + 0.10 * LEAST(100.0, j.median_household_income_hkd / 450.0)
            )),
            2
        ) AS site_opportunity_score
    FROM joined j
)
SELECT
    s.*,
    RANK() OVER (ORDER BY s.site_opportunity_score DESC, s.pop_65_plus_2031 DESC) AS site_priority_rank,
    RANK() OVER (
        PARTITION BY s.district_code
        ORDER BY s.site_opportunity_score DESC, s.pop_65_plus_2031 DESC
    ) AS district_tpu_rank
FROM scored s
ORDER BY site_priority_rank;
