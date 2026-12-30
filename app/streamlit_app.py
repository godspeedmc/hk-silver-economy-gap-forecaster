"""Hong Kong Healthcare & Elderly Care Capacity Gap Forecaster — Streamlit Executive Workbench."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from hk_silver_gap.config import DB_PATH, load_config
from hk_silver_gap.warehouse.duckdb_runner import query_dataframe

st.set_page_config(
    page_title="HK Silver Economy Capacity Gap Forecaster",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)

SEVERITY_COLORS = {
    "Critical": "#dc2626",
    "High": "#ea580c",
    "Moderate": "#d97706",
    "Stable": "#16a34a",
}

TIER_COLORS = {
    "Tier 1: Prime Private Clinic Hub": "#dc2626",
    "Tier 2: High-Acuity RCHE Deficit Zone": "#f97316",
    "Tier 3: Insurer Network Watchlist": "#eab308",
    "Tier 4: Well-Served Baseline": "#10b981",
}


@st.cache_data(ttl=300)
def load_warehouse_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    gap_df = query_dataframe(
        "SELECT * FROM gold_district_capacity_gap ORDER BY scenario_id, year, gap_rank",
        db_path=DB_PATH,
    )
    tpu_df = query_dataframe(
        "SELECT * FROM gold_tpu_clinic_opportunity ORDER BY site_priority_rank",
        db_path=DB_PATH,
    )
    dist_df = query_dataframe("SELECT * FROM pbi_dim_district ORDER BY district_code", db_path=DB_PATH)
    fac_df = query_dataframe("SELECT * FROM silver_facilities_clean", db_path=DB_PATH)
    return gap_df, tpu_df, dist_df, fac_df


def main() -> None:
    cfg = load_config()

    st.title("🏥 Hong Kong Silver Economy — Healthcare & Elderly Care Capacity Gap Forecaster")
    st.caption(
        "Dual-View Analytics Platform: Public Capacity-Gap Ranking (18 Districts, 2026–2031) & "
        "Private Clinic / Insurer Network Site Selection (TPU E2SFCA + NetworkX + K-Means)"
    )

    if not DB_PATH.exists():
        st.error(
            f"DuckDB warehouse not found at `{DB_PATH}`. "
            "Run `make all` (or `hk-silver-gap bootstrap && hk-silver-gap transform && hk-silver-gap spatial`) first."
        )
        return

    gap_df, tpu_df, dist_df, fac_df = load_warehouse_frames()

    # Sidebar Controls
    with st.sidebar:
        st.header("Forecast Controls")
        scenario_options = {sc_id: sc.label for sc_id, sc in cfg.scenarios.items()}
        selected_scenario = st.selectbox(
            "Projection Scenario",
            options=list(scenario_options.keys()),
            format_func=lambda k: scenario_options[k],
            index=0,
        )
        st.info(cfg.scenarios[selected_scenario].description)

        selected_year = st.slider(
            "Forecast Year",
            min_value=cfg.forecast_horizon.base_year,
            max_value=cfg.forecast_horizon.end_year,
            value=cfg.forecast_horizon.end_year,
            step=1,
        )

        regions = ["All Regions"] + sorted(dist_df["region"].unique().tolist())
        selected_region = st.selectbox("Region Filter", options=regions, index=0)

        st.divider()
        st.subheader("Private Clinic Economics (What-If)")
        blended_fee = st.slider("Blended Outpatient Fee (HK$)", 350, 900, 560, step=20)
        clinic_capacity = st.slider("Target Clinic Visits / Year", 18000, 40000, 28000, step=2000)

    # Filtered slices
    yr_slice = gap_df[(gap_df["scenario_id"] == selected_scenario) & (gap_df["year"] == selected_year)].merge(
        dist_df[["district_code", "lat", "lon", "gopc_clinic_count", "rche_home_count"]],
        on="district_code",
        how="left",
    )
    tpu_slice = tpu_df.copy()
    if selected_region != "All Regions":
        yr_slice = yr_slice[yr_slice["region"] == selected_region]
        tpu_slice = tpu_slice[tpu_slice["region"] == selected_region]

    # Dynamic private clinic revenue recalculation from sidebar sliders
    tpu_slice["sim_revenue_hkd_m"] = (tpu_slice["capturable_private_visits_2031"] * blended_fee / 1_000_000.0).round(2)
    tpu_slice["sim_new_clinics"] = (tpu_slice["capturable_private_visits_2031"] / float(clinic_capacity)).round(2)

    # Executive KPI Strip
    k1, k2, k3, k4, k5 = st.columns(5)
    total_65 = int(yr_slice["scen_pop_65_plus"].sum())
    total_85 = int(yr_slice["scen_pop_85_plus"].sum())
    total_bed_def = int(yr_slice["rche_bed_deficit"].clip(lower=0).sum())
    total_visit_def = int(yr_slice["primary_care_gap_visits"].clip(lower=0).sum())
    crit_cnt = int((yr_slice["severity_tier"] == "Critical").sum())

    k1.metric(f"65+ Population ({selected_year})", f"{total_65:,}")
    k2.metric(f"85+ Super-Aged ({selected_year})", f"{total_85:,}")
    k3.metric("RCHE Bed Deficit", f"{total_bed_def:,} beds")
    k4.metric("GOPC Annual Visit Deficit", f"{total_visit_def / 1e6:.2f}M")
    k5.metric("Critical-Tier Districts", f"{crit_cnt} / {len(yr_slice)}")

    tab1, tab2, tab3 = st.tabs(
        [
            "🏛️ Public Capacity Gap (18 Districts)",
            "🩺 Private Clinic & Insurer Site Selection (TPU)",
            "📈 5-Year Trajectories & Scenario Sensitivity",
        ]
    )

    with tab1:
        col_map, col_bar = st.columns([1.2, 1.0])
        with col_map:
            st.subheader(f"Healthcare Accessibility & Demand-Gap Index ({selected_year})")
            fig_map = px.scatter_mapbox(
                yr_slice,
                lat="lat",
                lon="lon",
                size="scen_pop_65_plus",
                color="demand_gap_index",
                color_continuous_scale="YlOrRd",
                range_color=[25, 85],
                size_max=34,
                zoom=10.0,
                center={"lat": 22.345, "lon": 114.145},
                hover_name="district_name",
                hover_data={
                    "gap_rank": True,
                    "ha_cluster": True,
                    "elderly_share_pct": ":.1f",
                    "quota_utilization_pct": ":.1f",
                    "bed_utilization_pct": ":.1f",
                    "rche_bed_deficit": ":,",
                    "lat": False,
                    "lon": False,
                },
                mapbox_style="carto-positron",
                height=460,
            )
            fig_map.update_layout(margin={"r": 0, "t": 10, "l": 0, "b": 0})
            st.plotly_chart(fig_map, use_container_width=True)

        with col_bar:
            st.subheader("District Gap Ranking (RANK() OVER)")
            ranked = yr_slice.sort_values("demand_gap_index", ascending=True)
            fig_bar = px.bar(
                ranked,
                x="demand_gap_index",
                y="district_name",
                color="severity_tier",
                color_discrete_map=SEVERITY_COLORS,
                orientation="h",
                text="demand_gap_index",
                height=460,
                labels={"demand_gap_index": "Demand-Gap Index (0-100)", "district_name": ""},
            )
            fig_bar.update_traces(texttemplate="%{text:.1f}", textposition="outside")
            fig_bar.update_layout(margin={"r": 25, "t": 10, "l": 0, "b": 0}, legend_title_text="Severity")
            st.plotly_chart(fig_bar, use_container_width=True)

        st.subheader("18-District Capacity & Rolling Deficit Ledger")
        display_cols = [
            "gap_rank",
            "district_name",
            "ha_cluster",
            "severity_tier",
            "demand_gap_index",
            "elderly_share_pct",
            "quota_utilization_pct",
            "primary_care_gap_visits",
            "bed_utilization_pct",
            "rche_bed_deficit",
            "rolling_3yr_bed_year_deficit",
            "district_e2sfca_norm",
        ]
        st.dataframe(
            yr_slice.sort_values("gap_rank")[display_cols],
            use_container_width=True,
            hide_index=True,
        )

    with tab2:
        st.markdown(
            "Designed for **Private Medical Groups** (*Town Health, Quality HealthCare, UMP*) and "
            "**Health/Life Insurers** (*AIA, Prudential, Bupa*) evaluating clinic expansion & outpatient network adequacy."
        )
        c1, c2 = st.columns([1.2, 1.0])
        with c1:
            st.subheader("TPU Expansion Clusters (GeoPandas + NetworkX E2SFCA + K-Means)")
            fig_tpu_map = px.scatter_mapbox(
                tpu_slice,
                lat="lat",
                lon="lon",
                size="pop_65_plus_2031",
                color="cluster_tier",
                color_discrete_map=TIER_COLORS,
                size_max=26,
                zoom=10.1,
                center={"lat": 22.345, "lon": 114.145},
                hover_name="tpu_name",
                hover_data={
                    "tpu_code": True,
                    "district_name": True,
                    "site_opportunity_score": ":.1f",
                    "e2sfca_composite_norm": ":.2f",
                    "nearest_gopc_minutes": ":.1f",
                    "sim_revenue_hkd_m": ":.2f",
                    "lat": False,
                    "lon": False,
                },
                mapbox_style="carto-positron",
                height=460,
            )
            fig_tpu_map.update_layout(margin={"r": 0, "t": 10, "l": 0, "b": 0}, legend_title_text="Cluster Tier")
            st.plotly_chart(fig_tpu_map, use_container_width=True)

        with c2:
            st.subheader("Underserved Demand vs. E2SFCA Accessibility")
            fig_quad = px.scatter(
                tpu_slice,
                x="e2sfca_composite_norm",
                y="pop_65_plus_2031",
                size="sim_revenue_hkd_m",
                color="cluster_tier",
                color_discrete_map=TIER_COLORS,
                hover_name="tpu_name",
                hover_data=["district_name", "nearest_gopc_minutes", "insurer_network_pressure_score"],
                height=460,
                labels={
                    "e2sfca_composite_norm": "E2SFCA Accessibility (Higher = Better Served)",
                    "pop_65_plus_2031": "Projected 65+ Residents (2031)",
                },
            )
            fig_quad.add_vline(x=float(tpu_slice["e2sfca_composite_norm"].median()), line_dash="dash", line_color="#64748b")
            fig_quad.add_hline(y=float(tpu_slice["pop_65_plus_2031"].median()), line_dash="dash", line_color="#64748b")
            fig_quad.update_layout(margin={"r": 10, "t": 10, "l": 10, "b": 10}, legend_title_text="")
            st.plotly_chart(fig_quad, use_container_width=True)

        st.subheader("Top Priority TPU Clinic Expansion Shortlist")
        tpu_cols = [
            "site_priority_rank",
            "tpu_code",
            "tpu_name",
            "district_name",
            "cluster_tier",
            "site_opportunity_score",
            "insurer_network_pressure_score",
            "pop_65_plus_2031",
            "e2sfca_composite_norm",
            "nearest_gopc_minutes",
            "nearest_mtr_station",
            "sim_revenue_hkd_m",
            "sim_new_clinics",
        ]
        st.dataframe(
            tpu_slice.sort_values("site_priority_rank")[tpu_cols].head(20),
            use_container_width=True,
            hide_index=True,
        )

    with tab3:
        st.subheader("Hong Kong-Wide 5-Year Deficit Trajectories by Scenario (2026–2031)")
        traj = (
            gap_df.groupby(["scenario_id", "scenario_label", "year"], as_index=False)
            .agg(
                rche_bed_deficit=("rche_bed_deficit", lambda s: int(s.clip(lower=0).sum())),
                primary_care_gap_visits=("primary_care_gap_visits", lambda s: int(s.clip(lower=0).sum())),
                avg_gap_index=("demand_gap_index", "mean"),
            )
        )
        t1, t2 = st.columns(2)
        with t1:
            fig_bed = px.line(
                traj,
                x="year",
                y="rche_bed_deficit",
                color="scenario_label",
                markers=True,
                title="Projected SWD RCHE Bed Deficit (2026–2031)",
                labels={"rche_bed_deficit": "Annual Bed Deficit", "year": "Year"},
            )
            st.plotly_chart(fig_bed, use_container_width=True)
        with t2:
            fig_vis = px.line(
                traj,
                x="year",
                y="primary_care_gap_visits",
                color="scenario_label",
                markers=True,
                title="Projected Public Primary-Care Visit Deficit (2026–2031)",
                labels={"primary_care_gap_visits": "Annual Unmet Visits", "year": "Year"},
            )
            st.plotly_chart(fig_vis, use_container_width=True)

        st.subheader("District Deep-Dive Comparison")
        chosen_districts = st.multiselect(
            "Select Districts to Compare",
            options=sorted(dist_df["district_name"].tolist()),
            default=["Wong Tai Sin", "Kwun Tong", "Sham Shui Po", "Eastern", "Tuen Mun"],
        )
        if chosen_districts:
            dd = gap_df[(gap_df["scenario_id"] == selected_scenario) & (gap_df["district_name"].isin(chosen_districts))]
            fig_dd = go.Figure()
            for d_name, grp in dd.groupby("district_name"):
                fig_dd.add_trace(
                    go.Scatter(
                        x=grp["year"],
                        y=grp["demand_gap_index"],
                        mode="lines+markers",
                        name=str(d_name),
                    )
                )
            fig_dd.update_layout(
                title=f"Demand-Gap Index Trajectory — {scenario_options[selected_scenario]}",
                xaxis_title="Year",
                yaxis_title="Demand-Gap Index (0-100)",
                height=380,
            )
            st.plotly_chart(fig_dd, use_container_width=True)

        with st.expander("Facility Footprint & Data Provenance"):
            st.write(f"Loaded **{len(fac_df)}** HA GOPC & DH EHC facilities across 18 Hong Kong districts.")
            st.dataframe(fac_df.head(25), use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
