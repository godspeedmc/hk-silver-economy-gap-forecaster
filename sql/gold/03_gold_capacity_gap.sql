-- =============================================================================
-- Layer 03: Gold Healthcare Accessibility & Demand-Gap Index (Window Analytics)
-- Implements:
--   1. District primary-care quota utilization & annual visit deficits
--   2. District SWD RCHE bed utilization & residential bed deficits
--   3. Composite Healthcare Accessibility & Demand-Gap Index (0-100)
--   4. RANK() OVER, PERCENT_RANK(), YoY rank shifts, rolling 3-yr & cumulative
--      5-yr deficit projections, and HA cluster peer benchmarking
-- =============================================================================

CREATE OR REPLACE TABLE gold_district_capacity_gap AS
WITH district_spatial AS (
    SELECT
        district_code,
        AVG(e2sfca_composite_norm) AS avg_e2sfca_norm,
        AVG(nearest_gopc_minutes) AS avg_nearest_gopc_minutes,
        AVG(nearest_mtr_walk_minutes) AS avg_nearest_mtr_minutes
    FROM bronze_tpu_spatial_scores
    GROUP BY district_code
),
raw_gaps AS (
    SELECT
        p.*,
        COALESCE(sp.avg_e2sfca_norm, 0.50) AS district_e2sfca_norm,
        COALESCE(sp.avg_nearest_gopc_minutes, 18.0) AS avg_nearest_gopc_minutes,
        COALESCE(sp.avg_nearest_mtr_minutes, 12.0) AS avg_nearest_mtr_minutes,
        -- Primary care quota pressure
        ROUND(100.0 * p.projected_public_visits_demand / NULLIF(p.projected_annual_quota_supply, 0), 2)
            AS quota_utilization_pct,
        CAST(ROUND(p.projected_public_visits_demand - p.projected_annual_quota_supply, 0) AS BIGINT)
            AS primary_care_gap_visits,
        -- Elderly care residential bed pressure
        ROUND(100.0 * p.projected_rche_bed_demand / NULLIF(p.projected_rche_bed_supply, 0), 2)
            AS bed_utilization_pct,
        CAST(ROUND(p.projected_rche_bed_demand - p.projected_rche_bed_supply, 0) AS BIGINT)
            AS rche_bed_deficit,
        -- Per-10k elderly supply ratios
        ROUND(10000.0 * p.projected_rche_bed_supply / NULLIF(p.scen_pop_65_plus, 0), 1)
            AS rche_beds_per_10k_elderly,
        ROUND(p.projected_annual_quota_supply / NULLIF(p.scen_pop_65_plus, 0), 2)
            AS gopc_quota_per_elderly
    FROM silver_scenario_projections p
    LEFT JOIN district_spatial sp ON p.district_code = sp.district_code
),
scored AS (
    SELECT
        r.*,
        -- Bounded 0-100 sub-scores for transparent, stable cross-year/cross-scenario comparability
        LEAST(100.0, GREATEST(0.0, (r.quota_utilization_pct - 60.0) / 1.15)) AS quota_pressure_score,
        LEAST(100.0, GREATEST(0.0, (r.bed_utilization_pct - 65.0) / 1.25)) AS bed_pressure_score,
        LEAST(100.0, GREATEST(0.0, (r.super_aged_85_share_pct - 2.0) * 18.0)) AS acuity_85_score,
        LEAST(100.0, GREATEST(0.0, (1.0 - r.district_e2sfca_norm) * 100.0)) AS accessibility_penalty_score
    FROM raw_gaps r
),
indexed AS (
    SELECT
        s.*,
        ROUND(
            0.35 * s.quota_pressure_score
            + 0.35 * s.bed_pressure_score
            + 0.15 * s.acuity_85_score
            + 0.15 * s.accessibility_penalty_score,
            2
        ) AS demand_gap_index
    FROM scored s
),
ranked AS (
    SELECT
        i.*,
        RANK() OVER (
            PARTITION BY i.year, i.scenario_id
            ORDER BY i.demand_gap_index DESC, i.rche_bed_deficit DESC
        ) AS gap_rank,
        ROUND(
            100.0 * PERCENT_RANK() OVER (
                PARTITION BY i.year, i.scenario_id
                ORDER BY i.demand_gap_index
            ),
            1
        ) AS gap_percentile,
        -- Rolling 3-year & cumulative 5-year deficit windows
        SUM(GREATEST(i.primary_care_gap_visits, 0)) OVER (
            PARTITION BY i.district_code, i.scenario_id
            ORDER BY i.year
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ) AS rolling_3yr_visit_deficit,
        SUM(GREATEST(i.primary_care_gap_visits, 0)) OVER (
            PARTITION BY i.district_code, i.scenario_id
            ORDER BY i.year
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS cumulative_visit_deficit,
        SUM(GREATEST(i.rche_bed_deficit, 0)) OVER (
            PARTITION BY i.district_code, i.scenario_id
            ORDER BY i.year
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ) AS rolling_3yr_bed_year_deficit,
        SUM(GREATEST(i.rche_bed_deficit, 0)) OVER (
            PARTITION BY i.district_code, i.scenario_id
            ORDER BY i.year
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS cumulative_bed_year_deficit,
        -- HA Cluster average peer benchmark
        ROUND(
            AVG(i.demand_gap_index) OVER (
                PARTITION BY i.ha_cluster, i.year, i.scenario_id
            ),
            2
        ) AS ha_cluster_avg_gap_index
    FROM indexed i
)
SELECT
    r.*,
    COALESCE(
        LAG(r.gap_rank) OVER (PARTITION BY r.district_code, r.scenario_id ORDER BY r.year) - r.gap_rank,
        0
    ) AS yoy_rank_movement,
    ROUND(r.demand_gap_index - r.ha_cluster_avg_gap_index, 2) AS gap_vs_cluster_delta,
    CASE
        WHEN r.demand_gap_index >= 68.0 THEN 'Critical'
        WHEN r.demand_gap_index >= 54.0 THEN 'High'
        WHEN r.demand_gap_index >= 40.0 THEN 'Moderate'
        ELSE 'Stable'
    END AS severity_tier
FROM ranked r
ORDER BY r.scenario_id, r.year, r.gap_rank;
