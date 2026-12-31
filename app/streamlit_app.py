"""Hong Kong Healthcare & Elderly Care Capacity Gap Forecaster — Bilingual Streamlit Workbench."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from hk_silver_gap.config import DB_PATH, load_config
from hk_silver_gap.i18n import REGION_ZH, SCENARIO_ZH, SEVERITY_ZH, TIER_ZH, t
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
    "嚴峻": "#dc2626",
    "高風險": "#ea580c",
    "中度": "#d97706",
    "平穩": "#16a34a",
}

TIER_COLORS = {
    "Tier 1: Prime Private Clinic Hub": "#dc2626",
    "Tier 2: High-Acuity RCHE Deficit Zone": "#f97316",
    "Tier 3: Insurer Network Watchlist": "#eab308",
    "Tier 4: Well-Served Baseline": "#10b981",
    "第一級：核心私營診所拓展點": "#dc2626",
    "第二級：高齡安老宿位短缺區": "#f97316",
    "第三級：保險門診網絡關注區": "#eab308",
    "第四級：服務基準充足區": "#10b981",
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


def _scenario_label(sc_id: str, en_label: str, lang: str) -> str:
    if lang == "zh_HK" and sc_id in SCENARIO_ZH:
        return SCENARIO_ZH[sc_id][0]
    return en_label


def _scenario_desc(sc_id: str, en_desc: str, lang: str) -> str:
    if lang == "zh_HK" and sc_id in SCENARIO_ZH:
        return SCENARIO_ZH[sc_id][1]
    return en_desc


def main() -> None:
    cfg = load_config()

    if "lang" not in st.session_state:
        st.session_state["lang"] = "en"
    lang = str(st.session_state["lang"])

    # Top-of-sidebar bilingual EN / 繁體中文 switch
    with st.sidebar:
        if st.button(t("lang_button", lang), use_container_width=True):
            st.session_state["lang"] = "zh_HK" if lang == "en" else "en"
            st.rerun()

    st.title(t("app_title", lang))
    st.caption(t("app_caption", lang))

    if not DB_PATH.exists():
        st.error(f"{t('missing_db', lang)} (`{DB_PATH}`)")
        return

    gap_df, tpu_df, dist_df, fac_df = load_warehouse_frames()
    zh_name_map = dict(zip(dist_df["district_code"], dist_df["district_name_zh"], strict=True))

    # Sidebar Controls
    with st.sidebar:
        st.header(t("sidebar_controls", lang))
        scenario_options = {sc_id: _scenario_label(sc_id, sc.label, lang) for sc_id, sc in cfg.scenarios.items()}
        selected_scenario = st.selectbox(
            t("scenario_label", lang),
            options=list(scenario_options.keys()),
            format_func=lambda k: scenario_options[k],
            index=0,
        )
        st.info(_scenario_desc(selected_scenario, cfg.scenarios[selected_scenario].description, lang))

        selected_year = st.slider(
            t("year_label", lang),
            min_value=cfg.forecast_horizon.base_year,
            max_value=cfg.forecast_horizon.end_year,
            value=cfg.forecast_horizon.end_year,
            step=1,
        )

        regions = ["ALL"] + sorted(dist_df["region"].unique().tolist())
        selected_region = st.selectbox(
            t("region_label", lang),
            options=regions,
            format_func=lambda r: t("all_regions", lang) if r == "ALL" else (REGION_ZH.get(r, r) if lang == "zh_HK" else r),
            index=0,
        )

        st.divider()
        st.subheader(t("econ_header", lang))
        blended_fee = st.slider(t("fee_label", lang), 350, 900, 560, step=20)
        clinic_capacity = st.slider(t("cap_label", lang), 18000, 40000, 28000, step=2000)

    # Filtered slices
    yr_slice = gap_df[(gap_df["scenario_id"] == selected_scenario) & (gap_df["year"] == selected_year)].merge(
        dist_df[["district_code", "lat", "lon", "gopc_clinic_count", "rche_home_count"]],
        on="district_code",
        how="left",
    )
    tpu_slice = tpu_df.copy()
    if selected_region != "ALL":
        yr_slice = yr_slice[yr_slice["region"] == selected_region]
        tpu_slice = tpu_slice[tpu_slice["region"] == selected_region]

    yr_slice["display_district"] = (
        yr_slice["district_name_zh"] if lang == "zh_HK" else yr_slice["district_name"]
    )
    yr_slice["display_severity"] = (
        yr_slice["severity_tier"].map(lambda s: SEVERITY_ZH.get(str(s), str(s)))
        if lang == "zh_HK"
        else yr_slice["severity_tier"]
    )
    tpu_slice["display_district"] = (
        tpu_slice["district_code"].map(lambda c: zh_name_map.get(str(c), str(c)))
        if lang == "zh_HK"
        else tpu_slice["district_name"]
    )
    tpu_slice["display_tier"] = (
        tpu_slice["cluster_tier"].map(lambda s: TIER_ZH.get(str(s), str(s)))
        if lang == "zh_HK"
        else tpu_slice["cluster_tier"]
    )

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

    k1.metric(f"{t('kpi_pop65', lang)} ({selected_year})", f"{total_65:,}")
    k2.metric(f"{t('kpi_pop85', lang)} ({selected_year})", f"{total_85:,}")
    k3.metric(t("kpi_bed_def", lang), f"{total_bed_def:,} {t('beds_unit', lang)}")
    k4.metric(t("kpi_visit_def", lang), f"{total_visit_def / 1e6:.2f}M")
    k5.metric(t("kpi_crit", lang), f"{crit_cnt} / {len(yr_slice)}")

    tab1, tab2, tab3 = st.tabs([t("tab_public", lang), t("tab_private", lang), t("tab_traj", lang)])

    with tab1:
        col_map, col_bar = st.columns([1.2, 1.0])
        with col_map:
            st.subheader(f"{t('map_title', lang)} ({selected_year})")
            fig_map = px.scatter_map(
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
                hover_name="display_district",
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
                map_style="open-street-map",
                height=460,
            )
            fig_map.update_layout(margin={"r": 0, "t": 10, "l": 0, "b": 0})
            st.plotly_chart(fig_map, use_container_width=True)

        with col_bar:
            st.subheader(t("rank_title", lang))
            ranked = yr_slice.sort_values("demand_gap_index", ascending=True)
            fig_bar = px.bar(
                ranked,
                x="demand_gap_index",
                y="display_district",
                color="display_severity",
                color_discrete_map=SEVERITY_COLORS,
                orientation="h",
                text="demand_gap_index",
                height=460,
                labels={"demand_gap_index": t("index_axis", lang), "display_district": ""},
            )
            fig_bar.update_traces(texttemplate="%{text:.1f}", textposition="outside")
            fig_bar.update_layout(
                margin={"r": 25, "t": 10, "l": 0, "b": 0},
                legend_title_text=t("severity_legend", lang),
            )
            st.plotly_chart(fig_bar, use_container_width=True)

        st.subheader(t("ledger_title", lang))
        display_cols = [
            "gap_rank",
            "display_district",
            "ha_cluster",
            "display_severity",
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
        st.markdown(t("private_intro", lang))
        c1, c2 = st.columns([1.2, 1.0])
        with c1:
            st.subheader(t("tpu_map_title", lang))
            fig_tpu_map = px.scatter_map(
                tpu_slice,
                lat="lat",
                lon="lon",
                size="pop_65_plus_2031",
                color="display_tier",
                color_discrete_map=TIER_COLORS,
                size_max=26,
                zoom=10.1,
                center={"lat": 22.345, "lon": 114.145},
                hover_name="tpu_name",
                hover_data={
                    "tpu_code": True,
                    "display_district": True,
                    "site_opportunity_score": ":.1f",
                    "e2sfca_composite_norm": ":.2f",
                    "nearest_gopc_minutes": ":.1f",
                    "sim_revenue_hkd_m": ":.2f",
                    "lat": False,
                    "lon": False,
                },
                map_style="open-street-map",
                height=460,
            )
            fig_tpu_map.update_layout(
                margin={"r": 0, "t": 10, "l": 0, "b": 0},
                legend_title_text=t("tier_legend", lang),
            )
            st.plotly_chart(fig_tpu_map, use_container_width=True)

        with c2:
            st.subheader(t("quad_title", lang))
            fig_quad = px.scatter(
                tpu_slice,
                x="e2sfca_composite_norm",
                y="pop_65_plus_2031",
                size="sim_revenue_hkd_m",
                color="display_tier",
                color_discrete_map=TIER_COLORS,
                hover_name="tpu_name",
                hover_data=["display_district", "nearest_gopc_minutes", "insurer_network_pressure_score"],
                height=460,
                labels={
                    "e2sfca_composite_norm": t("quad_x", lang),
                    "pop_65_plus_2031": t("quad_y", lang),
                },
            )
            fig_quad.add_vline(x=float(tpu_slice["e2sfca_composite_norm"].median()), line_dash="dash", line_color="#64748b")
            fig_quad.add_hline(y=float(tpu_slice["pop_65_plus_2031"].median()), line_dash="dash", line_color="#64748b")
            fig_quad.update_layout(margin={"r": 10, "t": 10, "l": 10, "b": 10}, legend_title_text="")
            st.plotly_chart(fig_quad, use_container_width=True)

        st.subheader(t("tpu_shortlist", lang))
        tpu_cols = [
            "site_priority_rank",
            "tpu_code",
            "tpu_name",
            "display_district",
            "display_tier",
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
        st.subheader(t("traj_header", lang))
        traj = (
            gap_df.groupby(["scenario_id", "scenario_label", "year"], as_index=False)
            .agg(
                rche_bed_deficit=("rche_bed_deficit", lambda s: int(s.clip(lower=0).sum())),
                primary_care_gap_visits=("primary_care_gap_visits", lambda s: int(s.clip(lower=0).sum())),
                avg_gap_index=("demand_gap_index", "mean"),
            )
        )
        traj["display_scenario"] = traj.apply(
            lambda r: _scenario_label(str(r["scenario_id"]), str(r["scenario_label"]), lang),
            axis=1,
        )
        t1, t2 = st.columns(2)
        with t1:
            fig_bed = px.line(
                traj,
                x="year",
                y="rche_bed_deficit",
                color="display_scenario",
                markers=True,
                title=t("traj_bed_title", lang),
                labels={"rche_bed_deficit": t("traj_bed_y", lang), "year": t("year_axis", lang), "display_scenario": ""},
            )
            st.plotly_chart(fig_bed, use_container_width=True)
        with t2:
            fig_vis = px.line(
                traj,
                x="year",
                y="primary_care_gap_visits",
                color="display_scenario",
                markers=True,
                title=t("traj_vis_title", lang),
                labels={"primary_care_gap_visits": t("traj_vis_y", lang), "year": t("year_axis", lang), "display_scenario": ""},
            )
            st.plotly_chart(fig_vis, use_container_width=True)

        st.subheader(t("deep_dive_title", lang))
        all_codes = sorted(dist_df["district_code"].tolist())
        en_name_map = dict(zip(dist_df["district_code"], dist_df["district_name"], strict=True))
        chosen_codes = st.multiselect(
            t("deep_dive_select", lang),
            options=all_codes,
            default=["WTS", "KT", "SSP", "EST", "TM"],
            format_func=lambda c: zh_name_map.get(c, c) if lang == "zh_HK" else en_name_map.get(c, c),
        )
        if chosen_codes:
            dd = gap_df[(gap_df["scenario_id"] == selected_scenario) & (gap_df["district_code"].isin(chosen_codes))]
            fig_dd = go.Figure()
            for code, grp in dd.groupby("district_code"):
                label = zh_name_map.get(str(code), str(code)) if lang == "zh_HK" else en_name_map.get(str(code), str(code))
                fig_dd.add_trace(
                    go.Scatter(
                        x=grp["year"],
                        y=grp["demand_gap_index"],
                        mode="lines+markers",
                        name=label,
                    )
                )
            fig_dd.update_layout(
                title=f"{t('deep_dive_chart', lang)} — {scenario_options[selected_scenario]}",
                xaxis_title=t("year_axis", lang),
                yaxis_title=t("index_axis", lang),
                height=380,
            )
            st.plotly_chart(fig_dd, use_container_width=True)

        with st.expander(t("provenance_expander", lang)):
            st.write(f"**{len(fac_df)}** HA GOPC & DH EHC facilities loaded across 18 Hong Kong districts.")
            st.dataframe(fac_df.head(25), use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
