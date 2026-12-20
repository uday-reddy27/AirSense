"""Second measured source: OpenAQ v3 (https://docs.openaq.org), used only to fill
cities the CPCB feed does not currently publish. Needs a free key in
OPENAQ_API_KEY; without it this module does nothing.

Strategy (kept small so the free rate limit is respected): list India's
monitoring locations once, pick the nearest one per missing city, then read
only those locations' latest values."""

from __future__ import annotations

import asyncio
import logging
import math
import os
import time
from datetime import datetime, timedelta, timezone

import httpx

BASE = "https://api.openaq.org/v3"
MAX_RADIUS_KM = 25.0
MAX_AGE = timedelta(hours=6)
LOCATIONS_TTL = 12 * 3600
log = logging.getLogger("airsense")

# OpenAQ parameter names -> names used by aqi.canonical()
PARAMS = {"pm25": "PM2.5", "pm10": "PM10", "no2": "NO2", "so2": "SO2", "co": "CO", "o3": "OZONE", "nh3": "NH3"}
UG_TO_MG = {"CO": 1 / 1000}  # OpenAQ reports CO in µg/m³ for most India sensors; AQI needs mg/m³

_locations: tuple[float, list[dict]] | None = None


def enabled() -> bool:
    return bool(os.getenv("OPENAQ_API_KEY", "").strip())


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p = math.pi / 180
    a = 0.5 - math.cos((lat2 - lat1) * p) / 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    return 12742 * math.asin(math.sqrt(a))


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=BASE,
        timeout=httpx.Timeout(20.0),
        headers={"X-API-Key": os.environ["OPENAQ_API_KEY"].strip(), "User-Agent": "AirSense/2.0 (+https://github.com/uday-reddy27/AirSense)"},
    )


async def india_locations(client: httpx.AsyncClient) -> list[dict]:
    global _locations
    if _locations and time.monotonic() - _locations[0] < LOCATIONS_TTL:
        return _locations[1]
    out: list[dict] = []
    for page in range(1, 6):  # up to 5000 locations
        r = await client.get("/locations", params={"iso": "IN", "limit": 1000, "page": page})
        r.raise_for_status()
        results = r.json().get("results", [])
        out += results
        if len(results) < 1000:
            break
    _locations = (time.monotonic(), out)
    return out


def nearest(locs: list[dict], lat: float, lon: float, now: datetime) -> list[dict]:
    """Up to 2 recently-reporting locations within MAX_RADIUS_KM, closest first."""
    scored = []
    for loc in locs:
        c = loc.get("coordinates") or {}
        if c.get("latitude") is None:
            continue
        last = ((loc.get("datetimeLast") or {}).get("utc")) or ""
        try:
            if now - datetime.fromisoformat(last.replace("Z", "+00:00")) > MAX_AGE:
                continue
        except ValueError:
            continue
        d = km(lat, lon, c["latitude"], c["longitude"])
        if d <= MAX_RADIUS_KM:
            scored.append((d, loc))
    scored.sort(key=lambda t: t[0])
    return [loc for _, loc in scored[:2]]


def to_records(state: str, city: str, loc: dict, latest: list[dict]) -> list[dict]:
    names = {s["id"]: (s.get("parameter") or {}) for s in loc.get("sensors", [])}
    rows = []
    for item in latest:
        p = names.get(item.get("sensorsId"), {})
        pid = PARAMS.get(str(p.get("name", "")).lower())
        value = item.get("value")
        if not pid or value is None or value < 0:
            continue
        if pid in UG_TO_MG and str(p.get("units", "")).startswith("µg"):
            value = value * UG_TO_MG[pid]
        rows.append({
            "state": state, "city": city, "station": loc.get("name") or f"OpenAQ {loc['id']}",
            "last_update": (item.get("datetime") or {}).get("utc"),
            "latitude": str((loc.get("coordinates") or {}).get("latitude")),
            "longitude": str((loc.get("coordinates") or {}).get("longitude")),
            "pollutant_id": pid, "avg_value": str(round(value, 3)), "_src": "openaq",
        })
    return rows


async def fetch_missing(targets: list[tuple[str, str, float, float]]) -> list[dict]:
    """targets: (city, state, lat, lon) for cities CPCB does not cover."""
    if not enabled() or not targets:
        return []
    now = datetime.now(timezone.utc)
    sem = asyncio.Semaphore(4)
    async with _client() as client:
        locs = await india_locations(client)

        async def one(city, state, lat, lon):
            rows: list[dict] = []
            for loc in nearest(locs, lat, lon, now):
                async with sem:
                    try:
                        r = await client.get(f"/locations/{loc['id']}/latest")
                        r.raise_for_status()
                    except httpx.HTTPError as exc:
                        log.warning("OpenAQ %s: %s", loc.get("id"), type(exc).__name__)
                        continue
                rows += to_records(state, city, loc, r.json().get("results", []))
            return rows

        batches = await asyncio.gather(*(one(*t) for t in targets))
    return [r for b in batches for r in b]
