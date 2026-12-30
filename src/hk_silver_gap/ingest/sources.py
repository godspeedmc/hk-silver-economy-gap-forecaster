"""Live HK open-data ingestion clients with deterministic fallback to pinned snapshots.

Supported official Hong Kong SAR PSI / DATA.GOV.HK endpoints:
- C&SD District Population & Age Projections (via data.gov.hk / C&SD open tables)
- Hospital Authority General Out-Patient Clinic (GOPC) & DH EHC facility registries
- Social Welfare Department (SWD) Residential Care Homes for the Elderly (RCHE) open registry
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from hk_silver_gap.config import RAW_DIR, ensure_directories

logger = logging.getLogger(__name__)

# Official DATA.GOV.HK / HK Gov discovery URLs (verified public PSI entrypoints)
OPEN_DATA_ENDPOINTS: dict[str, dict[str, str]] = {
    "csd_demographics": {
        "name": "C&SD 65+ / 85+ District Age Projections",
        "portal_url": "https://www.censtatd.gov.hk/en/scode150.html",
        "api_url": "https://www.censtatd.gov.hk/api/get.php?id=110-01001&lang=en&full_series=1",
        "local_file": "csd_district_age_projections.csv",
    },
    "ha_gopc": {
        "name": "Hospital Authority General Out-Patient Clinics (GOPC) & DH EHCs",
        "portal_url": "https://www.ha.org.hk/visitor/ha_visitor_index.asp?Content_ID=200250&Lang=ENG",
        "api_url": "https://www.ha.org.hk/opendata/facility-gopc.json",
        "local_file": "ha_gopc_ehc_facilities.csv",
    },
    "swd_rche": {
        "name": "Social Welfare Department Residential Care Homes for the Elderly (RCHE)",
        "portal_url": "https://data.gov.hk/en-datasets/category/health",
        "api_url": "https://www.swd.gov.hk/datagovhk/elderly/rche_en.json",
        "local_file": "swd_rche_facilities.csv",
    },
}


@dataclass(frozen=True)
class IngestResult:
    source_key: str
    status: str  # "live_api" | "fallback_snapshot" | "error"
    row_count: int
    output_path: Path
    fetched_at_utc: str
    message: str


def _try_fetch_json(url: str, timeout_s: float = 10.0) -> Any | None:
    """Attempt an HTTP GET expecting JSON, returning None on network/HTTP/parse errors."""
    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "hk-silver-economy-gap-forecaster/0.1"})
            resp.raise_for_status()
            return resp.json()
    except Exception as exc:  # noqa: BLE001 - intentional graceful fallback
        logger.info("Live fetch unavailable for %s (%s); using pinned snapshot.", url, exc)
        return None


def parse_ha_gopc_payload(payload: Any) -> pd.DataFrame | None:
    """Normalize a live HA GOPC JSON payload if it contains structured clinic records."""
    records: list[dict[str, Any]] = []
    items = payload if isinstance(payload, list) else payload.get("data", []) if isinstance(payload, dict) else []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        name = item.get("clinic_name") or item.get("name_en") or item.get("Institution Name")
        lat = item.get("latitude") or item.get("lat")
        lon = item.get("longitude") or item.get("lon")
        if not name or lat is None or lon is None:
            continue
        try:
            lat_f, lon_f = float(lat), float(lon)
        except (TypeError, ValueError):
            continue
        if not (22.15 <= lat_f <= 22.58 and 113.82 <= lon_f <= 114.44):
            continue
        records.append(
            {
                "facility_id": f"HA_LIVE_{idx + 1:03d}",
                "facility_name": str(name).strip(),
                "facility_type": "HA_GOPC",
                "district_code": str(item.get("district_code", "")).upper(),
                "ha_cluster": str(item.get("cluster_code", "")).upper(),
                "lat": lat_f,
                "lon": lon_f,
                "daily_quota_slots": int(item.get("daily_quota_slots", 240)),
                "annual_quota_visits": int(item.get("annual_quota_visits", 72000)),
                "evening_weekend_clinic": bool(item.get("evening_clinic", False)),
                "data_source_type": "official_api",
            }
        )
    if not records:
        return None
    return pd.DataFrame(records)


def parse_swd_rche_payload(payload: Any) -> pd.DataFrame | None:
    """Normalize a live SWD RCHE JSON payload into standard licensed-bed records."""
    records: list[dict[str, Any]] = []
    items = payload if isinstance(payload, list) else payload.get("data", []) if isinstance(payload, dict) else []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        name = item.get("name_en") or item.get("home_name") or item.get("Name of Home")
        beds = item.get("licensed_beds") or item.get("capacity") or item.get("Capacity")
        lat = item.get("latitude") or item.get("lat")
        lon = item.get("longitude") or item.get("lon")
        if not name or beds is None or lat is None or lon is None:
            continue
        try:
            beds_i = int(beds)
            lat_f, lon_f = float(lat), float(lon)
        except (TypeError, ValueError):
            continue
        if beds_i <= 0 or not (22.15 <= lat_f <= 22.58 and 113.82 <= lon_f <= 114.44):
            continue
        records.append(
            {
                "rche_id": f"SWD_LIVE_{idx + 1:04d}",
                "home_name": str(name).strip(),
                "district_code": str(item.get("district_code", "")).upper(),
                "operator_type": str(item.get("operator_type", "Private")),
                "care_tier": str(item.get("care_tier", "care_and_attention")),
                "lat": lat_f,
                "lon": lon_f,
                "licensed_beds": beds_i,
                "subsidized_beds": int(item.get("subsidized_beds", 0)),
                "occupancy_rate": float(item.get("occupancy_rate", 0.91)),
                "data_source_type": "official_api",
            }
        )
    if not records:
        return None
    return pd.DataFrame(records)


def ingest_source(source_key: str, *, allow_live: bool = True, raw_dir: Path | None = None) -> IngestResult:
    """Ingest a single source with live HTTP attempt and automatic pinned-snapshot fallback."""
    ensure_directories()
    target_dir = raw_dir or RAW_DIR
    meta = OPEN_DATA_ENDPOINTS[source_key]
    out_path = target_dir / meta["local_file"]
    now_iso = datetime.now(UTC).isoformat()

    if allow_live:
        payload = _try_fetch_json(meta["api_url"])
        if payload is not None:
            parsed: pd.DataFrame | None = None
            if source_key == "ha_gopc":
                parsed = parse_ha_gopc_payload(payload)
            elif source_key == "swd_rche":
                parsed = parse_swd_rche_payload(payload)
            if parsed is not None and not parsed.empty and (parsed["district_code"] != "").all():
                parsed.to_csv(out_path, index=False)
                return IngestResult(
                    source_key=source_key,
                    status="live_api",
                    row_count=len(parsed),
                    output_path=out_path,
                    fetched_at_utc=now_iso,
                    message=f"Fetched {len(parsed)} live records from {meta['api_url']}",
                )

    if out_path.exists():
        df = pd.read_csv(out_path)
        return IngestResult(
            source_key=source_key,
            status="fallback_snapshot",
            row_count=len(df),
            output_path=out_path,
            fetched_at_utc=now_iso,
            message=f"Using pinned local snapshot ({len(df)} rows) at {out_path.name}",
        )

    return IngestResult(
        source_key=source_key,
        status="error",
        row_count=0,
        output_path=out_path,
        fetched_at_utc=now_iso,
        message=f"Missing local snapshot {out_path}. Run `hk-silver-gap bootstrap` first.",
    )


def ingest_all_sources(
    source: str = "all",
    *,
    allow_live: bool = True,
    raw_dir: Path | None = None,
) -> list[IngestResult]:
    """Run ingestion for one or all configured Hong Kong open-data feeds."""
    keys = list(OPEN_DATA_ENDPOINTS.keys()) if source == "all" else [source]
    results = [ingest_source(k, allow_live=allow_live, raw_dir=raw_dir) for k in keys]

    manifest_path = (raw_dir or RAW_DIR) / "ingest_manifest.json"
    manifest = [
        {
            "source_key": r.source_key,
            "status": r.status,
            "row_count": r.row_count,
            "output_file": r.output_path.name,
            "fetched_at_utc": r.fetched_at_utc,
            "message": r.message,
        }
        for r in results
    ]
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return results
