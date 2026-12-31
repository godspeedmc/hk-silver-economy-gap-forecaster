"""Bilingual English / Traditional Chinese (zh_HK) translations for HK Silver Economy dashboards."""

from __future__ import annotations

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "lang_button": "🌐 切換至 繁體中文",
        "app_title": "🏥 Hong Kong Silver Economy — Healthcare & Elderly Care Capacity Gap Forecaster",
        "app_caption": (
            "Dual-View Analytics Platform: Public Capacity-Gap Ranking (18 Districts, 2026–2031) & "
            "Private Clinic / Insurer Network Site Selection (TPU E2SFCA + NetworkX + K-Means)"
        ),
        "sidebar_controls": "Forecast Controls",
        "scenario_label": "Projection Scenario",
        "year_label": "Forecast Year",
        "region_label": "Region Filter",
        "all_regions": "All Regions",
        "econ_header": "Private Clinic Economics (What-If)",
        "fee_label": "Blended Outpatient Fee (HK$)",
        "cap_label": "Target Clinic Visits / Year",
        "kpi_pop65": "65+ Population",
        "kpi_pop85": "85+ Super-Aged",
        "kpi_bed_def": "RCHE Bed Deficit",
        "kpi_visit_def": "GOPC Annual Visit Deficit",
        "kpi_crit": "Critical-Tier Districts",
        "beds_unit": "beds",
        "tab_public": "🏛️ Public Capacity Gap (18 Districts)",
        "tab_private": "🩺 Private Clinic & Insurer Site Selection (TPU)",
        "tab_traj": "📈 5-Year Trajectories & Scenario Sensitivity",
        "map_title": "Healthcare Accessibility & Demand-Gap Index",
        "rank_title": "District Gap Ranking (RANK() OVER)",
        "index_axis": "Demand-Gap Index (0-100)",
        "severity_legend": "Severity",
        "ledger_title": "18-District Capacity & Rolling Deficit Ledger",
        "private_intro": (
            "Designed for **Private Medical Groups** (*Town Health, Quality HealthCare, UMP*) and "
            "**Health/Life Insurers** (*AIA, Prudential, Bupa*) evaluating clinic expansion & outpatient network adequacy."
        ),
        "tpu_map_title": "TPU Expansion Clusters (GeoPandas + NetworkX E2SFCA + K-Means)",
        "tier_legend": "Cluster Tier",
        "quad_title": "Underserved Demand vs. E2SFCA Accessibility",
        "quad_x": "E2SFCA Accessibility (Higher = Better Served)",
        "quad_y": "Projected 65+ Residents (2031)",
        "tpu_shortlist": "Top Priority TPU Clinic Expansion Shortlist",
        "traj_header": "Hong Kong-Wide 5-Year Deficit Trajectories by Scenario (2026–2031)",
        "traj_bed_title": "Projected SWD RCHE Bed Deficit (2026–2031)",
        "traj_bed_y": "Annual Bed Deficit",
        "traj_vis_title": "Projected Public Primary-Care Visit Deficit (2026–2031)",
        "traj_vis_y": "Annual Unmet Visits",
        "year_axis": "Year",
        "deep_dive_title": "District Deep-Dive Comparison",
        "deep_dive_select": "Select Districts to Compare",
        "deep_dive_chart": "Demand-Gap Index Trajectory",
        "provenance_expander": "Facility Footprint & Data Provenance",
        "missing_db": "DuckDB warehouse not found. Run `make all` first.",
    },
    "zh_HK": {
        "lang_button": "🌐 Switch to English",
        "app_title": "🏥 香港銀髮經濟 — 醫療及安老服務承載力缺口預測平台",
        "app_caption": (
            "雙視角數據分析平台：十八區公共服務缺口排名（2026–2031）及 "
            "私營診所／保險網絡選址聚類（TPU E2SFCA + NetworkX + K-Means）"
        ),
        "sidebar_controls": "預測參數設定",
        "scenario_label": "推算情境",
        "year_label": "預測年份",
        "region_label": "地區篩選",
        "all_regions": "全港十八區",
        "econ_header": "私營診所經濟假設（情境模擬）",
        "fee_label": "綜合門診收費（港元）",
        "cap_label": "單間診所年均應診量（人次）",
        "kpi_pop65": "65歲及以上長者人口",
        "kpi_pop85": "85歲及以上高齡長者",
        "kpi_bed_def": "安老院舍宿位缺口",
        "kpi_visit_def": "普通科門診年均名額缺口",
        "kpi_crit": "嚴峻缺口分區數目",
        "beds_unit": "宿位",
        "tab_public": "🏛️ 公共醫療與安老缺口（十八區）",
        "tab_private": "🩺 私營診所及保險網絡選址（TPU）",
        "tab_traj": "📈 五年缺口走勢與情境敏感度",
        "map_title": "醫療可達度及供需缺口指數",
        "rank_title": "十八區缺口排名（RANK() OVER）",
        "index_axis": "供需缺口指數（0-100）",
        "severity_legend": "風險分級",
        "ledger_title": "十八區承載力與滾動缺口明細表",
        "private_intro": (
            "專為**私營醫療集團**（*康健、卓健、聯合醫務*）及**醫療／人壽保險公司**（*友邦、保誠、保柏*）打造，"
            "支援新診所選址評估及門診網絡充足度規劃。"
        ),
        "tpu_map_title": "規劃統計小區（TPU）擴展聚類（E2SFCA + K-Means）",
        "tier_legend": "聚類級別",
        "quad_title": "長者需求與 E2SFCA 可達度四象限",
        "quad_x": "E2SFCA 空間可達度（越高代表服務越充足）",
        "quad_y": "2031年預計65歲以上長者人口",
        "tpu_shortlist": "優先拓展 TPU 私營診所選址名單",
        "traj_header": "全港五年（2026–2031）多情境缺口走勢",
        "traj_bed_title": "預測社署安老院舍宿位缺口（2026–2031）",
        "traj_bed_y": "年度宿位缺口",
        "traj_vis_title": "預測公營普通科門診人次缺口（2026–2031）",
        "traj_vis_y": "年度未滿足求診人次",
        "year_axis": "年份",
        "deep_dive_title": "分區深度趨勢對比",
        "deep_dive_select": "選擇對比分區",
        "deep_dive_chart": "供需缺口指數五年走勢",
        "provenance_expander": "設施分佈與數據來源說明",
        "missing_db": "找不到 DuckDB 數據倉，請先執行 `make all`。",
    },
}

SCENARIO_ZH: dict[str, tuple[str, str]] = {
    "baseline": (
        "基準推算（統計處人口趨勢）",
        "按政府統計處 65+ 及 85+ 分區人口老化曲線，配合現有公營普通科門診名額及社署安老宿位增長推算。",
    ),
    "high_acuity_85_surge": (
        "高齡 85+ 重症需求激增",
        "高齡化及慢性病共病壓力上升情境：85+ 長者門診求診強度 +18%、安老宿位依賴率 +22%，公營人手維持不變。",
    ),
    "policy_private_expansion": (
        "政策擴容 + 私營診所分流",
        "醫管局門診名額每年增 2.2%、社署合約院舍宿位每年增 2.0%，配合公私營協作分流高缺口 TPU 需求。",
    ),
}

REGION_ZH: dict[str, str] = {
    "Hong Kong Island": "香港島",
    "Kowloon": "九龍",
    "New Territories": "新界",
}

SEVERITY_ZH: dict[str, str] = {
    "Critical": "嚴峻",
    "High": "高風險",
    "Moderate": "中度",
    "Stable": "平穩",
}

TIER_ZH: dict[str, str] = {
    "Tier 1: Prime Private Clinic Hub": "第一級：核心私營診所拓展點",
    "Tier 2: High-Acuity RCHE Deficit Zone": "第二級：高齡安老宿位短缺區",
    "Tier 3: Insurer Network Watchlist": "第三級：保險門診網絡關注區",
    "Tier 4: Well-Served Baseline": "第四級：服務基準充足區",
}


def t(key: str, lang: str = "en") -> str:
    """Translate a UI string key for 'en' or 'zh_HK'."""
    bucket = STRINGS.get(lang, STRINGS["en"])
    return bucket.get(key, STRINGS["en"].get(key, key))
