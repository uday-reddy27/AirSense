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
LATEST_TTL = 30 * 60        # OpenAQ stations report hourly, so 30 min of reuse costs no freshness
STALE_TTL = 4 * 3600        # keep serving a city's last good reading this long if OpenAQ hiccups
MIN_INTERVAL = 1.1          # seconds between calls, about 54/min against the 60/min free limit
log = logging.getLogger("airsense")

# OpenAQ parameter names -> names used by aqi.canonical()
PARAMS = {"pm25": "PM2.5", "pm10": "PM10", "no2": "NO2", "so2": "SO2", "co": "CO", "o3": "OZONE", "nh3": "NH3"}
UG_TO_MG = {"CO": 1 / 1000}  # OpenAQ reports CO in µg/m³ for most India sensors; AQI needs mg/m³

_locations: tuple[float, list[dict]] | None = None
_latest_cache: dict[int, tuple[float, list[dict]]] = {}
_last_good: dict[str, tuple[float, list[dict]]] = {}
_gate = asyncio.Lock()
_next_slot = 0.0
units_seen: dict[str, float] = {}  # "co ppb" -> latest raw value; shown in /api/health to diagnose unit issues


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


async def india_locations(client: httpx.AsyncClient, run: "_Run") -> list[dict]:
    global _locations
    out: list[dict] = []
    for page in range(1, 6):  # up to 5000 locations
        body = await _get(client, run, "/locations", iso="IN", limit=1000, page=page)
        if body is None:
            return out if out else (_locations[1] if _locations else [])
        results = body.get("results", [])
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
        units_seen[f"{p.get('name')} {p.get('units')}"] = value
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


def sufficient(rows: list[dict]) -> bool:
    """Enough pollutants for an AQI: 3+, one of them PM2.5 or PM10 (CPCB rule)."""
    names = {r["pollutant_id"] for r in rows}
    return len(names) >= 3 and bool(names & {"PM2.5", "PM10"})


async def _paced() -> None:
    """Global spacing between OpenAQ calls so the free rate limit (60/min) is never exceeded."""
    global _next_slot
    async with _gate:
        wait = _next_slot - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _next_slot = time.monotonic() + MIN_INTERVAL


class _Run:
    """State of one gap-fill pass: a wall-clock budget and a rate-limit stop flag."""

    def __init__(self, budget: float):
        self.end = time.monotonic() + budget
        self.blocked = False

    @property
    def over(self) -> bool:
        return self.blocked or time.monotonic() >= self.end


async def _get(client: httpx.AsyncClient, run: _Run, path: str, **params) -> dict | None:
    if run.over:
        return None
    await _paced()
    try:
        r = await client.get(path, params=params or None)
        if r.status_code == 429:
            run.blocked = True
            log.warning("OpenAQ rate limit reached; keeping cached values for the rest of this pass")
            return None
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError as exc:
        log.warning("OpenAQ %s: %s", path, type(exc).__name__)
        return None


async def _latest(client: httpx.AsyncClient, run: _Run, loc: dict) -> list[dict] | None:
    hit = _latest_cache.get(loc["id"])
    if hit and time.monotonic() - hit[0] < LATEST_TTL:
        return hit[1]
    body = await _get(client, run, f"/locations/{loc['id']}/latest")
    if body is None:
        return None
    results = body.get("results", [])
    _latest_cache[loc["id"]] = (time.monotonic(), results)
    return results


async def fetch_missing(targets: list[tuple[str, str, float, float]], budget: float = 25.0) -> list[dict]:
    """targets: (city, state, lat, lon) for cities CPCB does not cover.

    Never raises for upstream trouble and never throws away work: per-location
    results are cached (LATEST_TTL), and a city whose fetch fails or is cut off
    keeps its last good rows for up to STALE_TTL instead of flipping to modelled."""
    if not enabled() or not targets:
        return []
    now = datetime.now(timezone.utc)
    run = _Run(budget)
    async with _client() as client:
        locs = _locations[1] if _locations and time.monotonic() - _locations[0] < LOCATIONS_TTL else None
        if locs is None:
            try:
                locs = await india_locations(client, run)
            except httpx.HTTPError as exc:
                log.warning("OpenAQ location list failed: %s", type(exc).__name__)
                locs = []

        out: list[dict] = []
        for city, state, lat, lon in targets:
            rows: list[dict] = []
            for loc in nearest(locs, lat, lon, now):  # closest first; a 2nd station only if the 1st is not enough
                raw = await _latest(client, run, loc)
                if raw:
                    rows += to_records(state, city, loc, raw)
                if sufficient(rows):
                    break
            if rows and sufficient(rows):
                _last_good[city] = (time.monotonic(), rows)
                out += rows
            elif (old := _last_good.get(city)) and time.monotonic() - old[0] < STALE_TTL:
                out += old[1]
    return out
