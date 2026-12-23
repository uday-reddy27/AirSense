"""Current 10 m wind over a coarse grid of India, without any key. Open-Meteo
first; MET Norway if that fails (shared hosting IPs can hit Open-Meteo limits)."""

from __future__ import annotations

import asyncio
import logging
import time

import httpx

URL = "https://api.open-meteo.com/v1/forecast"
GRID = [(lat, lon) for lat in range(9, 34, 4) for lon in range(70, 97, 4)
        if not (lat <= 13 and (lon < 74 or lon > 80)) and not (lat >= 29 and lon > 80) and not (lat == 17 and lon > 82)]
MET_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
HEADERS = {"User-Agent": "AirSense/3.0 (+https://github.com/uday-reddy27/AirSense)"}  # MET Norway requires this
log = logging.getLogger("airsense")
_TTL = 1800
_cache: tuple[float, list[dict]] | None = None


def parse(payload: list[dict]) -> list[dict]:
    out = []
    for (lat, lon), item in zip(GRID, payload):
        cur = item.get("current") or {}
        if cur.get("wind_speed_10m") is not None and cur.get("wind_direction_10m") is not None:
            out.append({"lat": lat, "lon": lon, "speed": cur["wind_speed_10m"], "from_deg": cur["wind_direction_10m"]})
    return out


def parse_met(lat: float, lon: float, payload: dict) -> dict | None:
    try:
        now = payload["properties"]["timeseries"][0]["data"]["instant"]["details"]
        return {"lat": lat, "lon": lon, "speed": round(now["wind_speed"] * 3.6, 1), "from_deg": now["wind_from_direction"]}  # m/s -> km/h
    except (KeyError, IndexError, TypeError):
        return None


async def _open_meteo(client: httpx.AsyncClient) -> list[dict]:
    r = await client.get(URL, params={
        "latitude": ",".join(str(a) for a, _ in GRID), "longitude": ",".join(str(b) for _, b in GRID),
        "current": "wind_speed_10m,wind_direction_10m",
    })
    r.raise_for_status()
    return parse(r.json())


async def _met_norway(client: httpx.AsyncClient) -> list[dict]:
    gate = asyncio.Semaphore(5)

    async def one(lat: float, lon: float) -> dict | None:
        async with gate:
            try:
                r = await client.get(MET_URL, params={"lat": lat, "lon": lon})
                r.raise_for_status()
                return parse_met(lat, lon, r.json())
            except (httpx.HTTPError, ValueError):
                return None

    return [a for a in await asyncio.gather(*(one(*p) for p in GRID)) if a]


async def current() -> list[dict]:
    global _cache
    if _cache and time.monotonic() - _cache[0] < _TTL:
        return _cache[1]
    async with httpx.AsyncClient(timeout=15, headers=HEADERS) as client:
        arrows: list[dict] = []
        try:
            arrows = await _open_meteo(client)
        except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", "")
            log.warning("Open-Meteo wind failed: %s %s", type(exc).__name__, status)
        if not arrows:
            arrows = await _met_norway(client)
    if arrows:
        _cache = (time.monotonic(), arrows)
        return arrows
    if _cache:  # older wind is more useful than an error
        return _cache[1]
    raise httpx.HTTPError("no wind provider answered")
