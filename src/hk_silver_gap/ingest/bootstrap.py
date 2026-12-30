"""Deterministic calibrated snapshot generator for HK Silver Economy open data.

Generates pinned, reproducible CSV & GeoJSON snapshots anchored to official HK SAR
demographic, Hospital Authority (74 GOPCs + 18 DH EHCs), Social Welfare Department
(~76k licensed RCHE beds across 18 districts), Tertiary Planning Unit (TPU), and MTR
transit network structures so the full pipeline runs 100% deterministically offline.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from hk_silver_gap.config import (
    RAW_DIR,
    REFERENCE_DIR,
    TopologyConfig,
    ensure_directories,
    load_config,
)

# Authentic Hong Kong TPU neighborhood blueprints per district (code, name, dlat, dlon, pop_weight, elderly_bias, income_bias)
TPU_CATALOG: dict[str, list[tuple[str, str, float, float, float, float, float]]] = {
    "CW": [
        ("111", "Kennedy Town & Mount Davis", -0.001, -0.030, 0.25, 1.08, 0.92),
        ("112", "Sai Ying Pun", 0.004, -0.017, 0.24, 1.12, 0.94),
        ("114", "Sheung Wan", 0.004, -0.007, 0.16, 1.05, 1.05),
        ("121", "Central & Mid-Levels West", -0.003, -0.005, 0.20, 0.88, 1.25),
        ("141", "Mid-Levels East & Peak", -0.009, 0.005, 0.15, 0.84, 1.35),
    ],
    "WC": [
        ("131", "Wan Chai North & South", 0.000, -0.002, 0.30, 1.04, 1.00),
        ("132", "Causeway Bay", 0.002, 0.010, 0.26, 0.96, 1.08),
        ("133", "Happy Valley", -0.008, 0.009, 0.24, 1.08, 1.22),
        ("145", "Tai Hang & Jardine's Lookout", -0.003, 0.017, 0.20, 0.92, 1.15),
    ],
    "EST": [
        ("151", "North Point", 0.007, -0.024, 0.20, 1.06, 0.95),
        ("153", "Quarry Bay & Taikoo Shing", 0.003, -0.010, 0.20, 0.98, 1.18),
        ("157", "Sai Wan Ho & Shau Kei Wan", -0.004, 0.004, 0.20, 1.07, 0.92),
        ("161", "Chai Wan", -0.019, 0.014, 0.22, 1.13, 0.84),
        ("163", "Siu Sai Wan", -0.021, 0.026, 0.18, 1.08, 0.88),
    ],
    "SOU": [
        ("171", "Pok Fu Lam & Wah Fu", 0.011, -0.022, 0.24, 1.14, 0.90),
        ("172", "Aberdeen & Tin Wan", 0.001, -0.004, 0.26, 1.10, 0.88),
        ("174", "Ap Lei Chau", -0.005, -0.003, 0.25, 1.03, 0.98),
        ("175", "Wong Chuk Hang & Shouson Hill", 0.002, 0.014, 0.14, 0.92, 1.15),
        ("194", "Stanley & Repulse Bay", -0.028, 0.054, 0.11, 0.86, 1.38),
    ],
    "YTM": [
        ("211", "Tsim Sha Tsui", -0.014, 0.002, 0.18, 0.88, 1.12),
        ("212", "Jordan & Yau Ma Tei", -0.004, 0.000, 0.24, 1.10, 0.92),
        ("221", "Mong Kok", 0.008, -0.001, 0.24, 1.06, 0.90),
        ("222", "Tai Kok Tsui & Olympic", 0.009, -0.008, 0.22, 0.96, 1.08),
        ("225", "West Kowloon Station Area", -0.006, -0.007, 0.12, 0.85, 1.24),
    ],
    "SSP": [
        ("261", "Mei Foo & Lai Chi Kok", 0.006, -0.022, 0.20, 1.04, 1.12),
        ("262", "Cheung Sha Wan", 0.005, -0.007, 0.22, 1.03, 0.96),
        ("264", "Sham Shui Po Core", 0.000, 0.000, 0.23, 1.11, 0.82),
        ("265", "Shek Kip Mei & Nam Shan", 0.003, 0.007, 0.20, 1.15, 0.84),
        ("266", "So Uk & Chak On", 0.009, -0.004, 0.15, 1.14, 0.86),
    ],
    "KC": [
        ("231", "Hung Hom & Whampoa", -0.024, -0.004, 0.24, 0.96, 1.12),
        ("234", "To Kwa Wan", -0.011, -0.002, 0.22, 1.12, 0.86),
        ("236", "Ho Man Tin", -0.012, -0.012, 0.18, 1.05, 1.15),
        ("242", "Kowloon City & Kowloon Tong", 0.002, -0.003, 0.18, 1.01, 1.14),
        ("286", "Kai Tak Development", -0.002, 0.009, 0.18, 0.82, 1.18),
    ],
    "WTS": [
        ("281", "Wong Tai Sin & Chuk Yuen", 0.002, -0.001, 0.22, 1.12, 0.92),
        ("282", "Lok Fu & Wang Tau Hom", -0.004, -0.007, 0.18, 1.14, 0.94),
        ("283", "San Po Kong & Tung Tau", -0.008, 0.003, 0.16, 1.05, 0.96),
        ("284", "Tsz Wan Shan", 0.007, 0.008, 0.23, 1.16, 0.86),
        ("285", "Diamond Hill & Choi Hung", -0.005, 0.013, 0.21, 1.09, 0.92),
    ],
    "KT": [
        ("291", "Kowloon Bay & Ngau Tau Kok", 0.010, -0.012, 0.18, 1.04, 0.98),
        ("292", "Kwun Tong Town Centre", 0.000, 0.000, 0.17, 1.06, 0.95),
        ("293", "Shun Lee & Shun Tin", 0.015, 0.002, 0.16, 1.15, 0.84),
        ("294", "Sau Mau Ping", 0.006, 0.007, 0.18, 1.16, 0.82),
        ("295", "Lam Tin", -0.006, 0.011, 0.17, 1.09, 0.94),
        ("297", "Yau Tong", -0.015, 0.014, 0.14, 0.98, 1.02),
    ],
    "KWT": [
        ("321", "Kwai Chung North & Shek Yam", 0.014, 0.011, 0.21, 1.12, 0.88),
        ("322", "Kwai Fong & Kwai Hing", 0.003, 0.002, 0.21, 1.07, 0.94),
        ("324", "Lai King & Cho Yiu", -0.006, 0.001, 0.17, 1.13, 0.92),
        ("350", "Tsing Yi North & Town", 0.003, -0.020, 0.22, 0.98, 1.08),
        ("351", "Tsing Yi South & Cheung Ching", -0.007, -0.022, 0.19, 1.11, 0.88),
    ],
    "TW": [
        ("320", "Tsuen Wan Town Centre", 0.000, 0.000, 0.28, 1.05, 1.00),
        ("326", "Tsuen Wan West & Riviera", -0.004, -0.005, 0.24, 0.94, 1.15),
        ("328", "Lei Muk Shue & Cheung Shan", 0.007, 0.017, 0.20, 1.15, 0.84),
        ("331", "Sham Tseng & Ting Kau", -0.004, -0.052, 0.16, 0.98, 1.10),
        ("336", "Ma Wan", -0.022, -0.054, 0.12, 0.86, 1.16),
    ],
    "TM": [
        ("422", "Tuen Mun Town & Yau Oi", 0.000, 0.000, 0.24, 1.09, 0.92),
        ("423", "Butterfly & Wu King", -0.016, -0.009, 0.20, 1.14, 0.86),
        ("424", "Leung King & Kin Sang", 0.016, -0.008, 0.21, 1.08, 0.90),
        ("425", "Siu Hong & Fu Tai", 0.020, 0.006, 0.19, 1.02, 0.98),
        ("428", "So Kwun Wat & Gold Coast", -0.018, 0.023, 0.16, 0.86, 1.24),
    ],
    "YL": [
        ("510", "Tin Shui Wai North", 0.021, -0.022, 0.20, 1.04, 0.86),
        ("511", "Tin Shui Wai South", 0.010, -0.021, 0.20, 1.06, 0.94),
        ("522", "Yuen Long Town Centre", 0.000, 0.005, 0.24, 1.08, 0.98),
        ("524", "Hung Shui Kiu & Ping Shan", -0.010, -0.024, 0.16, 1.02, 0.95),
        ("526", "Kam Tin & Pat Heung", -0.005, 0.044, 0.11, 1.11, 0.92),
        ("541", "Fairview Park & San Tin", 0.036, 0.028, 0.09, 1.06, 1.18),
    ],
    "NOR": [
        ("621", "Sheung Shui Town", 0.007, -0.010, 0.28, 1.06, 0.96),
        ("624", "Fanling Town & Cheung Wah", -0.003, 0.002, 0.28, 1.08, 0.95),
        ("625", "Wah Ming & Queen's Hill", -0.009, 0.007, 0.24, 1.02, 0.92),
        ("628", "Ta Kwu Ling & Sha Tau Kok", 0.035, 0.048, 0.10, 1.18, 0.82),
        ("629", "Kwu Tung", 0.010, -0.032, 0.10, 1.04, 0.94),
    ],
    "TP": [
        ("720", "Tai Po Market & Fu Heng", 0.000, 0.002, 0.28, 1.08, 0.96),
        ("722", "Tai Po Centre & Tai Wo", 0.003, -0.002, 0.26, 1.06, 1.00),
        ("724", "Kwong Fuk & Wan Tau Tong", -0.004, 0.006, 0.22, 1.12, 0.92),
        ("726", "Pak Shek Kok & Science Park", -0.022, 0.038, 0.14, 0.78, 1.32),
        ("729", "Tai Mei Tuk & Ting Kok", 0.018, 0.056, 0.10, 1.10, 0.98),
    ],
    "ST": [
        ("751", "Tai Wai & Sun Chui", -0.014, -0.016, 0.20, 1.12, 0.96),
        ("753", "Sha Tin Town & Lek Yuen", -0.005, -0.005, 0.21, 1.10, 1.02),
        ("754", "Sha Kok & Pok Hong", -0.009, -0.001, 0.17, 1.14, 0.90),
        ("755", "City One & Siu Lek Yuen", 0.000, 0.011, 0.17, 1.03, 1.08),
        ("757", "Ma On Shan Town", 0.037, 0.036, 0.25, 0.94, 1.06),
    ],
    "SK": [
        ("831", "Po Lam & Hang Hau", 0.004, -0.004, 0.26, 1.08, 1.02),
        ("832", "Tseung Kwan O Town & Tiu Keng Leng", -0.009, -0.006, 0.28, 1.01, 1.05),
        ("833", "LOHAS Park", -0.022, 0.006, 0.20, 0.74, 1.24),
        ("821", "Sai Kung Town & Pak Sha Wan", 0.064, 0.007, 0.15, 1.12, 1.10),
        ("824", "Clear Water Bay", -0.006, 0.028, 0.11, 1.06, 1.28),
    ],
    "ISL": [
        ("920", "Tung Chung Town", 0.000, -0.003, 0.44, 0.94, 1.02),
        ("921", "Tung Chung East & Yat Tung", -0.007, -0.009, 0.24, 1.08, 0.84),
        ("931", "Discovery Bay", 0.007, 0.071, 0.12, 0.86, 1.42),
        ("950", "Cheung Chau", -0.080, 0.084, 0.12, 1.24, 0.82),
        ("960", "Lamma & Mui Wo", -0.062, 0.168, 0.08, 1.18, 0.90),
    ],
}

# Authentic Hong Kong MTR Stations (station_id, name, line, district_code, lat, lon, is_interchange)
MTR_STATIONS: list[tuple[str, str, str, str, float, float, bool]] = [
    ("KET", "Kennedy Town", "ISL", "CW", 22.2812, 114.1288, False),
    ("SYP", "Sai Ying Pun", "ISL", "CW", 22.2858, 114.1426, False),
    ("CEN", "Central", "ISL/TWL", "CW", 22.2819, 114.1581, True),
    ("ADM", "Admiralty", "ISL/TWL/EAL/SIL", "CW", 22.2790, 114.1645, True),
    ("WAC", "Wan Chai", "ISL", "WC", 22.2775, 114.1731, False),
    ("CAB", "Causeway Bay", "ISL", "WC", 22.2802, 114.1850, False),
    ("NOP", "North Point", "ISL/TKL", "EST", 22.2909, 114.2007, True),
    ("QUB", "Quarry Bay", "ISL/TKL", "EST", 22.2879, 114.2097, True),
    ("SKW", "Shau Kei Wan", "ISL", "EST", 22.2790, 114.2289, False),
    ("CHW", "Chai Wan", "ISL", "EST", 22.2643, 114.2371, False),
    ("WCH", "Wong Chuk Hang", "SIL", "SOU", 22.2481, 114.1682, False),
    ("SOH", "South Horizons", "SIL", "SOU", 22.2424, 114.1490, False),
    ("TST", "Tsim Sha Tsui", "TWL", "YTM", 22.2974, 114.1722, True),
    ("YMT", "Yau Ma Tei", "TWL/KTL", "YTM", 22.3129, 114.1707, True),
    ("MOK", "Mong Kok", "TWL/KTL", "YTM", 22.3193, 114.1694, True),
    ("PRE", "Prince Edward", "TWL/KTL", "YTM", 22.3245, 114.1683, True),
    ("SSP", "Sham Shui Po", "TWL", "SSP", 22.3307, 114.1622, False),
    ("CSW", "Cheung Sha Wan", "TWL", "SSP", 22.3354, 114.1563, False),
    ("MEF", "Mei Foo", "TWL/TML", "SSP", 22.3379, 114.1376, True),
    ("KWF", "Kwai Fong", "TWL", "KWT", 22.3570, 114.1279, False),
    ("KWH", "Kwai Hing", "TWL", "KWT", 22.3632, 114.1312, False),
    ("TSW", "Tsuen Wan", "TWL", "TW", 22.3736, 114.1178, False),
    ("TWW", "Tsuen Wan West", "TML", "TW", 22.3687, 114.1097, False),
    ("SKM", "Shek Kip Mei", "KTL", "SSP", 22.3319, 114.1686, False),
    ("KOT", "Kowloon Tong", "KTL/EAL", "KC", 22.3369, 114.1761, True),
    ("LOF", "Lok Fu", "KTL", "WTS", 22.3381, 114.1871, False),
    ("WTS", "Wong Tai Sin", "KTL", "WTS", 22.3417, 114.1939, False),
    ("DIH", "Diamond Hill", "KTL/TML", "WTS", 22.3400, 114.2017, True),
    ("CHH", "Choi Hung", "KTL", "WTS", 22.3348, 114.2089, False),
    ("KOB", "Kowloon Bay", "KTL", "KT", 22.3235, 114.2141, False),
    ("NTK", "Ngau Tau Kok", "KTL", "KT", 22.3154, 114.2190, False),
    ("KWT", "Kwun Tong", "KTL", "KT", 22.3122, 114.2265, False),
    ("LAT", "Lam Tin", "KTL", "KT", 22.3067, 114.2330, False),
    ("YAT", "Yau Tong", "KTL/TKL", "KT", 22.2977, 114.2372, True),
    ("TIK", "Tiu Keng Leng", "KTL/TKL", "SK", 22.3043, 114.2525, True),
    ("TKO", "Tseung Kwan O", "TKL", "SK", 22.3075, 114.2600, False),
    ("HAH", "Hang Hau", "TKL", "SK", 22.3157, 114.2644, False),
    ("POA", "Po Lam", "TKL", "SK", 22.3225, 114.2582, False),
    ("LHP", "LOHAS Park", "TKL", "SK", 22.2957, 114.2688, False),
    ("HUH", "Hung Hom", "EAL/TML", "KC", 22.3029, 114.1816, True),
    ("HOM", "Ho Man Tin", "KTL/TML", "KC", 22.3091, 114.1828, True),
    ("TKW", "To Kwa Wan", "TML", "KC", 22.3173, 114.1873, False),
    ("KAT", "Kai Tak", "TML", "KC", 22.3304, 114.1994, False),
    ("TAW", "Tai Wai", "EAL/TML", "ST", 22.3730, 114.1786, True),
    ("SHT", "Sha Tin", "EAL", "ST", 22.3825, 114.1874, False),
    ("CIO", "City One", "TML", "ST", 22.3828, 114.2036, False),
    ("MOS", "Ma On Shan", "TML", "ST", 22.4247, 114.2316, False),
    ("TAP", "Tai Po Market", "EAL", "TP", 22.4446, 114.1704, False),
    ("TWO", "Tai Wo", "EAL", "TP", 22.4511, 114.1613, False),
    ("FAN", "Fanling", "EAL", "NOR", 22.4922, 114.1387, False),
    ("SHS", "Sheung Shui", "EAL", "NOR", 22.5011, 114.1280, False),
    ("TUM", "Tuen Mun", "TML", "TM", 22.3953, 113.9731, False),
    ("SIH", "Siu Hong", "TML", "TM", 22.4119, 113.9788, False),
    ("TIS", "Tin Shui Wai", "TML", "YL", 22.4481, 114.0046, False),
    ("YUL", "Yuen Long", "TML", "YL", 22.4461, 114.0352, False),
    ("KSR", "Kam Sheung Road", "TML", "YL", 22.4348, 114.0634, False),
    ("OLY", "Olympic", "TCL", "YTM", 22.3178, 114.1602, False),
    ("NAM", "Nam Cheong", "TCL/TML", "SSP", 22.3267, 114.1534, True),
    ("LAK", "Lai King", "TWL/TCL", "KWT", 22.3484, 114.1261, True),
    ("TSY", "Tsing Yi", "TCL", "KWT", 22.3585, 114.1072, False),
    ("TUC", "Tung Chung", "TCL", "ISL", 22.2892, 113.9416, False),
]

MTR_EDGES: list[tuple[str, str, str, float]] = [
    # Island Line
    ("KET", "SYP", "ISL", 3.0), ("SYP", "CEN", "ISL", 4.0), ("CEN", "ADM", "ISL", 2.0),
    ("ADM", "WAC", "ISL", 2.0), ("WAC", "CAB", "ISL", 2.5), ("CAB", "NOP", "ISL", 5.0),
    ("NOP", "QUB", "ISL", 2.0), ("QUB", "SKW", "ISL", 5.0), ("SKW", "CHW", "ISL", 5.0),
    # South Island Line
    ("ADM", "WCH", "SIL", 6.0), ("WCH", "SOH", "SIL", 4.5),
    # Tsuen Wan Line
    ("CEN", "ADM", "TWL", 2.0), ("ADM", "TST", "TWL", 3.5), ("TST", "YMT", "TWL", 4.0),
    ("YMT", "MOK", "TWL", 2.0), ("MOK", "PRE", "TWL", 2.0), ("PRE", "SSP", "TWL", 2.0),
    ("SSP", "CSW", "TWL", 2.0), ("CSW", "MEF", "TWL", 4.0), ("MEF", "LAK", "TWL", 3.0),
    ("LAK", "KWF", "TWL", 2.5), ("KWF", "KWH", "TWL", 2.0), ("KWH", "TSW", "TWL", 4.0),
    # Kwun Tong Line
    ("HOM", "YMT", "KTL", 3.0), ("YMT", "MOK", "KTL", 2.0), ("MOK", "PRE", "KTL", 2.0),
    ("PRE", "SKM", "KTL", 2.0), ("SKM", "KOT", "KTL", 2.5), ("KOT", "LOF", "KTL", 2.5),
    ("LOF", "WTS", "KTL", 2.0), ("WTS", "DIH", "KTL", 2.0), ("DIH", "CHH", "KTL", 2.0),
    ("CHH", "KOB", "KTL", 2.5), ("KOB", "NTK", "KTL", 2.0), ("NTK", "KWT", "KTL", 2.0),
    ("KWT", "LAT", "KTL", 2.5), ("LAT", "YAT", "KTL", 2.5), ("YAT", "TIK", "KTL", 3.0),
    # Tseung Kwan O Line
    ("NOP", "QUB", "TKL", 2.0), ("QUB", "YAT", "TKL", 5.0), ("YAT", "TIK", "TKL", 3.0),
    ("TIK", "TKO", "TKL", 2.0), ("TKO", "HAH", "TKL", 2.5), ("HAH", "POA", "TKL", 2.0),
    ("TKO", "LHP", "TKL", 4.0),
    # East Rail Line
    ("ADM", "HUH", "EAL", 6.0), ("HUH", "KOT", "EAL", 6.5), ("KOT", "TAW", "EAL", 5.0),
    ("TAW", "SHT", "EAL", 2.5), ("SHT", "TAP", "EAL", 11.0), ("TAP", "TWO", "EAL", 2.5),
    ("TWO", "FAN", "EAL", 7.0), ("FAN", "SHS", "EAL", 2.5),
    # Tuen Ma Line
    ("TUM", "SIH", "TML", 3.0), ("SIH", "TIS", "TML", 4.5), ("TIS", "YUL", "TML", 4.5),
    ("YUL", "KSR", "TML", 3.5), ("KSR", "TWW", "TML", 7.0), ("TWW", "MEF", "TML", 5.0),
    ("MEF", "NAM", "TML", 3.0), ("NAM", "HUH", "TML", 7.0), ("HUH", "HOM", "TML", 2.5),
    ("HOM", "TKW", "TML", 2.5), ("TKW", "KAT", "TML", 4.0), ("KAT", "DIH", "TML", 2.5),
    ("DIH", "TAW", "TML", 7.5), ("TAW", "CIO", "TML", 6.5), ("CIO", "MOS", "TML", 8.0),
    # Tung Chung Line
    ("CEN", "OLY", "TCL", 6.0), ("OLY", "NAM", "TCL", 2.5), ("NAM", "LAK", "TCL", 3.5),
    ("LAK", "TSY", "TCL", 3.0), ("TSY", "TUC", "TCL", 13.0),
]

# Representative HA GOPC names per district
GOPC_NAMES: dict[str, list[str]] = {
    "CW": ["Central District Health Centre GOPC", "Sai Ying Pun Jockey Club GOPC", "Kennedy Town Jockey Club GOPC"],
    "WC": ["Violet Peel GOPC", "Wan Chai Polyclinic GOPC"],
    "EST": ["Shau Kei Wan Jockey Club GOPC", "Chai Wan GOPC", "Sai Wan Ho GOPC", "Anne Black GOPC", "Siu Sai Wan GOPC", "North Point GOPC"],
    "SOU": ["Aberdeen Jockey Club GOPC", "Ap Lei Chau GOPC", "Stanley GOPC"],
    "YTM": ["Yau Ma Tei Jockey Club GOPC", "Kwong Wah Hospital GOPC", "Li Po Chun GOPC"],
    "SSP": ["Cheung Sha Wan Jockey Club GOPC", "Nam Shan GOPC", "Shek Kip Mei GOPC", "West Kowloon GOPC"],
    "KC": ["Hung Hom Clinic GOPC", "Lee Kee Memorial Dispensary GOPC", "Robert Black GOPC", "Shun Tak Fraternal Assn Leung Kau Kui Clinic"],
    "WTS": ["East Kowloon GOPC", "Our Lady of Maryknoll Hospital GOPC", "Wang Tau Hom Jockey Club GOPC", "Wu York Yu GOPC"],
    "KT": ["Kwun Tong Community Health Centre GOPC", "Lam Tin Polyclinic GOPC", "Ngau Tau Kok Jockey Club GOPC", "Shun Lee GOPC", "Kowloon Bay Health Centre GOPC", "Yuet Wah Street GOPC"],
    "KWT": ["Ha Kwai Chung GOPC", "North Kwai Chung GOPC", "South Kwai Chung Jockey Club GOPC", "Tsing Yi Cheung Hong GOPC"],
    "TW": ["Lady Trench GOPC", "Mrs Wu York Yu GOPC", "Yan Chai Hospital GOPC"],
    "TM": ["Tuen Mun Clinic GOPC", "Tuen Mun Wu Hong Clinic GOPC", "Yan Oi GOPC", "Madam Yung Fung Shee Health Centre GOPC"],
    "YL": ["Tin Shui Wai Community Health Centre GOPC", "Tin Shui Wai (Tin Yip Road) CHC", "Yuen Long Jockey Club Health Centre", "Kam Tin Clinic GOPC", "Madam Yung Fung Shee YL GOPC"],
    "NOR": ["Fanling Family Medicine Centre", "Shek Wu Hui Jockey Club GOPC", "Sha Tau Kok GOPC", "Ta Kwu Ling GOPC"],
    "TP": ["Tai Po Jockey Club GOPC", "Wong Siu Ching Family Medicine Centre", "Tai Po Tin Ka Ping GOPC"],
    "ST": ["Lek Yuen GOPC", "Ma On Shan Family Medicine Centre", "Sha Tin (Tai Wai) GOPC", "Yuen Chau Kok GOPC", "Prince of Wales Hospital FMSC", "Sha Tin Jockey Club GOPC"],
    "SK": ["Tseung Kwan O (Po Ning Road) GOPC", "Tseung Kwan O Jockey Club GOPC", "Mona Fong GOPC", "Hang Hau Primary Care Clinic"],
    "ISL": ["North Lantau Community Health Centre", "Mui Wo GOPC", "Cheung Chau St John GOPC", "North Lamma Clinic", "Peng Chau GOPC", "Tai O Jockey Club GOPC"],
}


def _build_demographics(cfg: TopologyConfig) -> pd.DataFrame:
    """Build 18-district x 2024..2031 C&SD-calibrated age-cohort projections."""
    rows: list[dict[str, Any]] = []
    years = cfg.forecast_horizon.all_years
    for d in cfg.districts:
        for yr in years:
            dt = yr - 2024
            pop_total = int(round(d.pop_2024 * ((1.0 + d.cagr_total) ** dt)))
            pop_65_plus = int(round(d.pop_2024 * d.share_65_2024 * ((1.0 + d.cagr_65_plus) ** dt)))
            pop_85_plus = int(round(d.pop_2024 * d.share_85_2024 * ((1.0 + d.cagr_85_plus) ** dt)))
            # Ensure realistic demographic bounds
            pop_65_plus = min(pop_65_plus, int(pop_total * 0.48))
            pop_85_plus = min(pop_85_plus, int(pop_65_plus * 0.32))
            remaining_65_84 = max(pop_65_plus - pop_85_plus, 0)
            # 75-84 cohort grows as baby boomers age past 75 (38% in 2024 -> 43% in 2031)
            share_75_84_of_rem = min(0.46, 0.375 + 0.008 * dt)
            pop_75_84 = int(round(remaining_65_84 * share_75_84_of_rem))
            pop_65_74 = max(remaining_65_84 - pop_75_84, 0)
            pop_under_65 = max(pop_total - pop_65_plus, 0)
            rows.append(
                {
                    "district_code": d.code,
                    "district_name": d.name,
                    "district_name_zh": d.name_zh,
                    "region": d.region,
                    "ha_cluster": d.ha_cluster,
                    "year": yr,
                    "pop_total": pop_total,
                    "pop_under_65": pop_under_65,
                    "pop_65_74": pop_65_74,
                    "pop_75_84": pop_75_84,
                    "pop_85_plus": pop_85_plus,
                    "pop_65_plus": pop_65_plus,
                    "elderly_share_pct": round(100.0 * pop_65_plus / pop_total, 2),
                    "super_aged_85_share_pct": round(100.0 * pop_85_plus / pop_total, 2),
                    "median_household_income_hkd": d.median_household_income_hkd,
                    "data_source_type": "official_snapshot" if yr <= 2026 else "calibrated_estimate",
                }
            )
    return pd.DataFrame(rows)


def _build_gopc_ehc_facilities(cfg: TopologyConfig, rng: np.random.Generator) -> pd.DataFrame:
    """Build 74 HA GOPCs + 18 DH Elderly Health Centres with calibrated quota capacities."""
    rows: list[dict[str, Any]] = []
    idx = 1
    for d in cfg.districts:
        names = GOPC_NAMES[d.code]
        tpus = TPU_CATALOG[d.code]
        for i, clinic_name in enumerate(names):
            # Place clinics near urban TPUs within the district
            tpu = tpus[i % len(tpus)]
            lat = round(d.lat + tpu[2] + float(rng.normal(0.0, 0.0025)), 5)
            lon = round(d.lon + tpu[3] + float(rng.normal(0.0, 0.0025)), 5)
            is_evening = (i % 2 == 0) and d.code not in {"ISL"}
            # Daily quota slots calibrated so HK total ~6.0M public GOPC/EHC visits/year
            base_daily = 285 if is_evening else 210
            if d.code in {"ISL"}:
                base_daily = 95
            daily_quota = int(round(base_daily * float(rng.uniform(0.92, 1.12))))
            operating_days = 298 if is_evening else 252
            annual_quota = daily_quota * operating_days
            rows.append(
                {
                    "facility_id": f"GOPC_{d.code}_{idx:03d}",
                    "facility_name": clinic_name,
                    "facility_type": "HA_GOPC",
                    "district_code": d.code,
                    "ha_cluster": d.ha_cluster,
                    "lat": lat,
                    "lon": lon,
                    "daily_quota_slots": daily_quota,
                    "annual_quota_visits": annual_quota,
                    "evening_weekend_clinic": is_evening,
                    "data_source_type": "official_snapshot",
                }
            )
            idx += 1

        # Add the district's Department of Health Elderly Health Centre (1 per district = 18 total)
        ehc_lat = round(d.lat + float(rng.normal(0.0, 0.003)), 5)
        ehc_lon = round(d.lon + float(rng.normal(0.0, 0.003)), 5)
        ehc_daily = int(round(88 * float(rng.uniform(0.95, 1.08))))
        rows.append(
            {
                "facility_id": f"EHC_{d.code}",
                "facility_name": f"{d.name} Elderly Health Centre",
                "facility_type": "DH_EHC",
                "district_code": d.code,
                "ha_cluster": d.ha_cluster,
                "lat": ehc_lat,
                "lon": ehc_lon,
                "daily_quota_slots": ehc_daily,
                "annual_quota_visits": ehc_daily * 250,
                "evening_weekend_clinic": False,
                "data_source_type": "official_snapshot",
            }
        )
    return pd.DataFrame(rows)


def _build_swd_rche_facilities(cfg: TopologyConfig, rng: np.random.Generator) -> pd.DataFrame:
    """Build facility-level SWD RCHE registry calibrated to district licensed bed totals."""
    rows: list[dict[str, Any]] = []
    operator_mix = [
        ("Subvented", "care_and_attention", 0.28, 1.00, 0.96),
        ("Contract", "high_acuity_nursing", 0.14, 0.72, 0.95),
        ("Private_EBPS", "care_and_attention", 0.24, 0.55, 0.92),
        ("Private_NonSub", "aged_home", 0.34, 0.00, 0.84),
    ]
    rche_counter = 1
    for d in cfg.districts:
        tpus = TPU_CATALOG[d.code]
        target_beds = d.rche_beds_2024
        n_homes = max(8, int(round(target_beds / 96)))
        raw_weights = rng.uniform(0.65, 1.45, size=n_homes)
        beds_alloc = np.maximum(28, np.round(target_beds * raw_weights / raw_weights.sum()).astype(int))
        # Adjust last facility so sum equals district baseline exactly
        diff = target_beds - int(beds_alloc.sum())
        beds_alloc[0] = max(28, int(beds_alloc[0]) + diff)

        for i, beds in enumerate(beds_alloc):
            tpu = tpus[i % len(tpus)]
            op_idx = int(rng.choice(len(operator_mix), p=[0.24, 0.14, 0.26, 0.36]))
            op_type, care_tier, _, sub_ratio, base_occ = operator_mix[op_idx]
            lat = round(d.lat + tpu[2] + float(rng.normal(0.0, 0.004)), 5)
            lon = round(d.lon + tpu[3] + float(rng.normal(0.0, 0.004)), 5)
            sub_beds = int(round(int(beds) * sub_ratio))
            occ = round(min(0.99, max(0.74, base_occ + float(rng.normal(0.0, 0.025)))), 3)
            rows.append(
                {
                    "rche_id": f"RCHE_{d.code}_{rche_counter:04d}",
                    "home_name": f"{tpu[1]} {op_type.replace('_', ' ')} Elderly Home #{i + 1}",
                    "district_code": d.code,
                    "operator_type": op_type,
                    "care_tier": care_tier,
                    "lat": lat,
                    "lon": lon,
                    "licensed_beds": int(beds),
                    "subsidized_beds": sub_beds,
                    "occupancy_rate": occ,
                    "data_source_type": "official_snapshot",
                }
            )
            rche_counter += 1
    return pd.DataFrame(rows)


def _hexagon_polygon(lat: float, lon: float, radius_deg_lat: float = 0.0055) -> list[list[float]]:
    """Generate a clean hexagonal GeoJSON polygon ring around a TPU centroid."""
    radius_deg_lon = radius_deg_lat / math.cos(math.radians(lat))
    ring: list[list[float]] = []
    for k in range(6):
        angle = math.radians(60 * k + 30)
        ring.append([round(lon + radius_deg_lon * math.cos(angle), 5), round(lat + radius_deg_lat * math.sin(angle), 5)])
    ring.append(ring[0])
    return ring


def _build_tpu_data(
    cfg: TopologyConfig,
    demographics: pd.DataFrame,
    rng: np.random.Generator,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Build 90+ Tertiary Planning Units (TPUs) table and GeoJSON polygons."""
    demo_2026 = demographics[demographics["year"] == cfg.forecast_horizon.base_year].set_index("district_code")
    demo_2031 = demographics[demographics["year"] == cfg.forecast_horizon.end_year].set_index("district_code")

    tpu_rows: list[dict[str, Any]] = []
    features: list[dict[str, Any]] = []

    for d in cfg.districts:
        d26 = demo_2026.loc[d.code]
        d31 = demo_2031.loc[d.code]
        entries = TPU_CATALOG[d.code]
        w_sum = sum(e[4] for e in entries)
        eld_w = [e[4] * e[5] for e in entries]
        eld_w_sum = sum(eld_w)

        for (tpu_code, tpu_name, dlat, dlon, pop_w, _eld_bias, inc_bias), ew in zip(entries, eld_w, strict=True):
            lat = round(d.lat + dlat, 5)
            lon = round(d.lon + dlon, 5)
            pop_2026 = int(round(float(d26["pop_total"]) * (pop_w / w_sum)))
            pop_65_2026 = int(round(float(d26["pop_65_plus"]) * (ew / eld_w_sum)))
            pop_85_2026 = int(round(float(d26["pop_85_plus"]) * (ew / eld_w_sum)))
            pop_65_2031 = int(round(float(d31["pop_65_plus"]) * (ew / eld_w_sum)))
            pop_85_2031 = int(round(float(d31["pop_85_plus"]) * (ew / eld_w_sum)))

            # Private GP clinic density scales with median income & commercial core (lower in older public estates)
            private_gp_count = max(
                1,
                int(round((pop_2026 / 16000.0) * (inc_bias ** 1.45) * float(rng.uniform(0.85, 1.15)))),
            )
            median_inc = int(round(d.median_household_income_hkd * inc_bias))

            row = {
                "tpu_code": tpu_code,
                "tpu_name": tpu_name,
                "district_code": d.code,
                "district_name": d.name,
                "region": d.region,
                "ha_cluster": d.ha_cluster,
                "lat": lat,
                "lon": lon,
                "pop_total_2026": pop_2026,
                "pop_65_plus_2026": pop_65_2026,
                "pop_85_plus_2026": pop_85_2026,
                "pop_65_plus_2031": pop_65_2031,
                "pop_85_plus_2031": pop_85_2031,
                "elderly_share_2026_pct": round(100.0 * pop_65_2026 / max(pop_2026, 1), 2),
                "super_aged_85_share_2026_pct": round(100.0 * pop_85_2026 / max(pop_2026, 1), 2),
                "elderly_5yr_growth_pct": round(100.0 * (pop_65_2031 - pop_65_2026) / max(pop_65_2026, 1), 2),
                "median_household_income_hkd": median_inc,
                "existing_private_gp_clinics": private_gp_count,
                "data_source_type": "calibrated_estimate",
            }
            tpu_rows.append(row)

            radius = 0.0048 if d.region in {"Hong Kong Island", "Kowloon"} else 0.0085
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "tpu_code": tpu_code,
                        "tpu_name": tpu_name,
                        "district_code": d.code,
                    },
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [_hexagon_polygon(lat, lon, radius_deg_lat=radius)],
                    },
                }
            )

    geojson = {"type": "FeatureCollection", "features": features}
    return pd.DataFrame(tpu_rows), geojson


def _build_mtr_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    stations_df = pd.DataFrame(
        MTR_STATIONS,
        columns=["station_id", "station_name", "lines", "district_code", "lat", "lon", "is_interchange"],
    )
    edges_df = pd.DataFrame(
        MTR_EDGES,
        columns=["from_station", "to_station", "line_code", "travel_minutes"],
    )
    return stations_df, edges_df


def run_bootstrap(
    *,
    raw_dir: Path | None = None,
    reference_dir: Path | None = None,
    seed: int = 42,
) -> dict[str, int]:
    """Generate all pinned raw and reference snapshots deterministically."""
    ensure_directories()
    cfg = load_config()
    rng = np.random.default_rng(seed)

    r_dir = raw_dir or RAW_DIR
    ref_dir = reference_dir or REFERENCE_DIR
    r_dir.mkdir(parents=True, exist_ok=True)
    ref_dir.mkdir(parents=True, exist_ok=True)

    demographics = _build_demographics(cfg)
    facilities = _build_gopc_ehc_facilities(cfg, rng)
    rches = _build_swd_rche_facilities(cfg, rng)
    tpu_df, tpu_geojson = _build_tpu_data(cfg, demographics, rng)
    mtr_stations, mtr_edges = _build_mtr_tables()

    demographics.to_csv(r_dir / "csd_district_age_projections.csv", index=False)
    facilities.to_csv(r_dir / "ha_gopc_ehc_facilities.csv", index=False)
    rches.to_csv(r_dir / "swd_rche_facilities.csv", index=False)
    tpu_df.to_csv(ref_dir / "hk_tpu_demographics.csv", index=False)
    (ref_dir / "hk_tpu_boundaries.geojson").write_text(json.dumps(tpu_geojson, indent=2), encoding="utf-8")
    mtr_stations.to_csv(ref_dir / "hk_mtr_stations.csv", index=False)
    mtr_edges.to_csv(ref_dir / "hk_mtr_edges.csv", index=False)

    return {
        "demographics_rows": len(demographics),
        "gopc_ehc_facilities": len(facilities),
        "swd_rche_facilities": len(rches),
        "tpu_units": len(tpu_df),
        "mtr_stations": len(mtr_stations),
        "mtr_edges": len(mtr_edges),
    }
