# Hong Kong Healthcare & Elderly Care Capacity Gap Forecaster ("Silver Economy")

An end-to-end **Hong Kong Silver Economy Healthcare Analytics & Spatial Site-Selection Engine** mapping **C&SD 65+ and 85+ district age-cohort projections (2026–2031)** against **Hospital Authority General Out-Patient Clinic (GOPC)** locations/quotas, **Department of Health Elderly Health Centres (EHCs)**, and **Social Welfare Department (SWD) Residential Care Homes for the Elderly (RCHEs)**.

Built as a **dual-view decision platform** for Hong Kong's three core healthcare stakeholders:
- **Public Healthcare Planners (HA / SWD / Health Bureau)**: 18-district primary-care quota and RCHE bed deficit forecasting (`RANK() OVER`, rolling 3-year & cumulative 5-year deficit windows) across 3 interactive scenarios.
- **Private Medical Groups (*Town Health, Quality HealthCare, UMP*)**: Sub-district **Tertiary Planning Unit (TPU)** clustering (`GeoPandas` + `NetworkX` multi-modal E2SFCA + `K-Means`/`DBSCAN`) to pinpoint high-ROI new clinic expansion sites.
- **Health & Life Insurers (*AIA, Prudential, Bupa*)**: Outpatient network-adequacy pressure scoring and silver-economy demand sizing by TPU and HA cluster.

---

## Architecture

```mermaid
flowchart LR
    CSD["C&SD 65+ / 85+\nDistrict Projections"] --> ING["Python Ingestion\n(Live DATA.GOV.HK Fetch +\nPinned Calibrated Snapshots)"]
    HA["HA GOPC (74) &\nDH EHC (18) Quotas"] --> ING
    SWD["SWD RCHE\nLicensed Bed Registry"] --> ING
    GEO["91 HK TPUs &\n61-Station MTR Graph"] --> ING

    ING --> BRONZE["DuckDB Bronze\n(01_schema.sql)"]
    BRONZE --> SILVER["DuckDB Silver\n(02_silver_clean.sql:\nLAG() YoY Growth &\n3-Scenario Demand/Supply)"]
    SILVER --> SPATIAL["Python Spatial Engine\n(GeoPandas EPSG:2326 +\nNetworkX E2SFCA +\nK-Means / DBSCAN TPUs)"]
    SPATIAL --> GOLD["DuckDB Gold\n(03_gold_capacity_gap.sql:\nRANK() OVER & Rolling 3/5-Yr\n04_gold_tpu_opportunity.sql)"]

    GOLD --> PBI["Power BI Star Schema\n(Parquet/CSV + 10 DAX Measures)"]
    GOLD --> APP["Streamlit Dual-View\nExecutive Workbench"]
    GOLD --> PAGES["GitHub Pages Monitor\n(docs/index.html + latest.json)"]
```

---

## Key Data Science & Engineering Highlights

1. **DuckDB Medallion SQL Warehouse (`sql/bronze` → `sql/silver` → `sql/gold` → `sql/powerbi`)**:
   - **Window Functions (`03_gold_capacity_gap.sql`)**: Joins C&SD age-cohort growth rates with HA GOPC/EHC quota utilization and SWD RCHE bed supply using `RANK() OVER (PARTITION BY year, scenario_id ORDER BY demand_gap_index DESC)`, `PERCENT_RANK()`, `LAG()` YoY rank movement, rolling 3-year & cumulative 5-year deficit sums (`ROWS BETWEEN 2 PRECEDING AND CURRENT ROW`), and HA cluster peer benchmarking (`AVG() OVER (PARTITION BY ha_cluster, ...)`).
   - **Healthcare Accessibility & Demand-Gap Index (0–100)**: Transparent weighted composite combining Primary-Care Quota Pressure (35%), RCHE Bed Deficit Pressure (35%), Super-Aged 85+ Acuity Share (15%), and Spatial E2SFCA Accessibility Penalty (15%).
   - **Automated Data Quality Checks (`duckdb_runner.py`)**: Enforces exact 18-district coverage, zero duplicate `(district_code, year, scenario_id)` keys, bounded `[0, 100]` scores, and contiguous `1..18` ranking per slice.

2. **Multi-Modal Spatial Accessibility (`GeoPandas` + `NetworkX` E2SFCA)**:
   - Projects all 91 TPUs, 92 GOPC/EHC facilities, SWD RCHE hubs, and 61 MTR stations into **Hong Kong 1980 Grid (`EPSG:2326`)** for accurate meter-level distance computation.
   - Builds an undirected weighted **`NetworkX`** transit graph combining MTR rail corridors, walking edges (4.5 km/h with HK 1.25× terraced-topography circuity), and feeder-bus links (16 km/h + wait penalty).
   - Computes **Enhanced Two-Step Floating Catchment Area (E2SFCA)** scores using stepped Gaussian impedance bands (`≤15m: 1.00`, `≤30m: 0.60`, `≤45m: 0.25`) for both primary-care quotas and RCHE beds.

3. **TPU Site-Selection Clustering (`scikit-learn` K-Means + DBSCAN)**:
   - Segments TPUs into four deterministically ranked tiers:
     - **Tier 1: Prime Private Clinic Hub** (high 2031 elderly volume, weak transit-adjusted GOPC access, strong clinic revenue potential)
     - **Tier 2: High-Acuity RCHE Deficit Zone**
     - **Tier 3: Insurer Network Watchlist**
     - **Tier 4: Well-Served Baseline**
   - Uses `DBSCAN` to flag spatially isolated rural/outlying-island service deserts (e.g., Cheung Chau, Lamma, Ta Kwu Ling).

4. **5-Year (2026–2031) 3-Scenario Forecaster**:
   - `baseline`: Official C&SD-calibrated aging curve with current funded supply trajectory.
   - `high_acuity_85_surge`: Elevated longevity & multimorbidity (+18% primary care & +22% RCHE utilization among 85+ super-aged residents).
   - `policy_private_expansion`: Phased HA GOPC quota lift (+2.2% YoY), SWD contract RCHE pipeline (+2.0% YoY), and private clinic diversion capturing excess demand in underserved TPUs.

5. **Interactive Dashboards & Power BI Star Schema**:
   - **Streamlit Workbench (`app/streamlit_app.py`)**: Interactive scenario selector, 2026–2031 slider, private clinic fee/capacity What-If sliders, dual-view Mapbox maps, and trajectory plots.
   - **GitHub Pages Dashboard (`docs/index.html`)**: Zero-backend Leaflet + Plotly.js monitor powered by `docs/data/latest.json`.
   - **Power BI Star Schema (`docs/POWER_BI_GUIDE.md`)**: 7 exported Parquet/CSV tables + 10 documented executive DAX measures.

---

## Quickstart

```bash
# 1. Install package and dev dependencies
make setup

# 2. Run the full end-to-end pipeline
#    (Bootstrap -> DuckDB SQL -> GeoPandas/NetworkX E2SFCA & Clustering -> 5-Yr Forecast -> Power BI -> GitHub Pages)
make all

# 3. Attempt live DATA.GOV.HK / C&SD / HA / SWD fetch (with automatic fallback to pinned snapshots)
make ingest

# 4. Run quality gates (pytest, ruff, mypy)
make test
make lint
make typecheck

# 5. Launch the interactive Streamlit Executive Workbench
make dashboard
```

---

## Data Provenance & Transparency

All schemas and baselines are anchored to Hong Kong SAR Public Sector Information (PSI) portals:
- **Census and Statistics Department (C&SD)**: [District Population & Age Projections](https://www.censtatd.gov.hk/en/scode150.html)
- **Hospital Authority (HA)**: [General Out-Patient Clinics (GOPC) Directory & Services](https://www.ha.org.hk/visitor/ha_visitor_index.asp?Content_ID=200250&Lang=ENG)
- **Social Welfare Department (SWD)**: [Residential Care Homes for the Elderly (RCHE) Open Data](https://data.gov.hk/en-datasets/category/health)

Because official HK government portals mix machine-readable APIs with PDF/HTML tables (e.g., clinic-level daily GOPC quotas and 2027–2031 district-by-TPU breakdowns), every record carries an explicit `data_source_type` provenance column (`official_api`, `official_snapshot`, or `calibrated_estimate`). Running `make all` executes **100% deterministically offline** using pinned snapshots while `make ingest` seamlessly refreshes from live `DATA.GOV.HK` endpoints when reachable.
