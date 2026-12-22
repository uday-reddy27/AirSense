"""On-demand lookup for any Indian town without a monitoring station.

The name is geocoded (Open-Meteo), then given a clearly-marked modelled estimate
for that point. Results are kept in a small bounded cache."""

from __future__ import annotations

import time

import httpx

from . import modelled
from .cpcb import build_snapshot
from .geo import GEOCODE_URL

TTL = 30 * 60
MAX_PLACES = 300
_places: dict[tuple[str, str], tuple[float, dict, list[dict]]] = {}


async def geocode(name: str) -> tuple[str, str, float, float] | None:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(GEOCODE_URL, params={"name": name, "count": 5, "countryCode": "IN"})
        r.raise_for_status()
        for hit in r.json().get("results") or []:
            if hit.get("country_code") == "IN" and str(hit.get("feature_code", "PPL")).startswith(("PPL", "ADM")):
                return hit["name"], hit.get("admin1") or "India", hit["latitude"], hit["longitude"]
    return None


def cached(state: str, city: str) -> tuple[dict, list[dict]] | None:
    """(city, stations) for a previously looked-up place that is still fresh."""
    hit = _places.get((state.lower(), city.lower()))
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1], hit[2]
    return None


async def estimate(name: str, state: str, lat: float, lon: float) -> dict | None:
    if hit := cached(state, name):
        return hit[0]
    snap = build_snapshot(await modelled.fetch_rows([(name, state, lat, lon)]), source="modelled")
    if not snap["cities"]:
        return None
    while len(_places) >= MAX_PLACES:
        del _places[next(iter(_places))]
    city = snap["cities"][0]
    _places[(city["state"].lower(), city["city"].lower())] = (time.monotonic(), city, snap["stations"])
    return city
