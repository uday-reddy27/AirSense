"""Current 10 m wind over a coarse grid of India (Open-Meteo, no key)."""

from __future__ import annotations

import time

import httpx

URL = "https://api.open-meteo.com/v1/forecast"
GRID = [(lat, lon) for lat in range(9, 34, 4) for lon in range(70, 97, 4)
        if not (lat <= 13 and (lon < 74 or lon > 80)) and not (lat >= 29 and lon > 80) and not (lat == 17 and lon > 82)]
_TTL = 1800
_cache: tuple[float, list[dict]] | None = None


def parse(payload: list[dict]) -> list[dict]:
    out = []
    for (lat, lon), item in zip(GRID, payload):
        cur = item.get("current") or {}
        if cur.get("wind_speed_10m") is not None and cur.get("wind_direction_10m") is not None:
            out.append({"lat": lat, "lon": lon, "speed": cur["wind_speed_10m"], "from_deg": cur["wind_direction_10m"]})
    return out


async def current() -> list[dict]:
    global _cache
    if _cache and time.monotonic() - _cache[0] < _TTL:
        return _cache[1]
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(URL, params={
            "latitude": ",".join(str(a) for a, _ in GRID), "longitude": ",".join(str(b) for _, b in GRID),
            "current": "wind_speed_10m,wind_direction_10m",
        })
        r.raise_for_status()
        arrows = parse(r.json())
    _cache = (time.monotonic(), arrows)
    return arrows
