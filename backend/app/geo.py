"""City coordinates: built-in table first, Open-Meteo geocoding as fallback.

Resolved lookups are cached in memory and on disk so a restart does not
re-geocode every city.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import httpx

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
CACHE_FILE = Path(os.getenv("GEO_CACHE", Path(__file__).resolve().parent / "geo_cache.json"))

# (lat, lon) for major CPCB-covered cities, so the common case needs no network.
BUILTIN: dict[str, tuple[float, float]] = {
    "delhi": (28.6139, 77.2090), "mumbai": (19.0760, 72.8777), "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946), "chennai": (13.0827, 80.2707), "kolkata": (22.5726, 88.3639),
    "hyderabad": (17.3850, 78.4867), "pune": (18.5204, 73.8567), "ahmedabad": (23.0225, 72.5714),
    "jaipur": (26.9124, 75.7873), "lucknow": (26.8467, 80.9462), "kanpur": (26.4499, 80.3319),
    "patna": (25.5941, 85.1376), "bhopal": (23.2599, 77.4126), "indore": (22.7196, 75.8577),
    "nagpur": (21.1458, 79.0882), "visakhapatnam": (17.6868, 83.2185), "surat": (21.1702, 72.8311),
    "chandigarh": (30.7333, 76.7794), "gurugram": (28.4595, 77.0266), "gurgaon": (28.4595, 77.0266),
    "noida": (28.5355, 77.3910), "ghaziabad": (28.6692, 77.4538), "faridabad": (28.4089, 77.3178),
    "varanasi": (25.3176, 82.9739), "agra": (27.1767, 78.0081), "amritsar": (31.6340, 74.8723),
    "ludhiana": (30.9010, 75.8573), "jodhpur": (26.2389, 73.0243), "ranchi": (23.3441, 85.3096),
    "guwahati": (26.1445, 91.7362), "bhubaneswar": (20.2961, 85.8245), "thiruvananthapuram": (8.5241, 76.9366),
    "kochi": (9.9312, 76.2673), "coimbatore": (11.0168, 76.9558), "mysuru": (12.2958, 76.6394),
    "raipur": (21.2514, 81.6296), "dehradun": (30.3165, 78.0322), "srinagar": (34.0837, 74.7973),
    "shillong": (25.5788, 91.8933), "aizawl": (23.7271, 92.7176), "imphal": (24.8170, 93.9368),
    "panaji": (15.4909, 73.8278), "vijayawada": (16.5062, 80.6480), "amaravati": (16.5730, 80.3575),
    "gandhinagar": (23.2156, 72.6369), "jabalpur": (23.1815, 79.9864), "meerut": (28.9845, 77.7064),
    "prayagraj": (25.4358, 81.8463), "allahabad": (25.4358, 81.8463), "howrah": (22.5958, 88.2636),
    "nashik": (19.9975, 73.7898), "thane": (19.2183, 72.9781), "navi mumbai": (19.0330, 73.0297),
    "rajkot": (22.3039, 70.8022), "vadodara": (22.3072, 73.1812), "madurai": (9.9252, 78.1198),
    "jalandhar": (31.3260, 75.5762), "gaya": (24.7914, 85.0002), "muzaffarpur": (26.1209, 85.3647),
    "siliguri": (26.7271, 88.3953), "asansol": (23.6739, 86.9524), "durgapur": (23.5204, 87.3119),
    "kota": (25.2138, 75.8648), "ujjain": (23.1765, 75.7885), "gwalior": (26.2183, 78.1828),
    "bhiwadi": (28.2104, 76.8603), "alwar": (27.5530, 76.6346), "bathinda": (30.2110, 74.9455),
    "talcher": (20.9490, 85.2330), "singrauli": (24.1997, 82.6750), "korba": (22.3595, 82.7501),
}

_cache: dict[str, tuple[float, float] | None] = {}


def _load() -> None:
    if _cache or not CACHE_FILE.exists():
        return
    try:
        raw = json.loads(CACHE_FILE.read_text())
        _cache.update({k: tuple(v) if v else None for k, v in raw.items()})
    except (OSError, ValueError):
        pass


def _save() -> None:
    try:
        CACHE_FILE.write_text(json.dumps(_cache))
    except OSError:
        pass  # read-only filesystem on some hosts; memory cache still works


def lookup(city: str) -> tuple[float, float] | None:
    _load()
    key = city.strip().lower()
    return BUILTIN.get(key) or _cache.get(key)


async def resolve_many(cities: list[str], concurrency: int = 8) -> None:
    """Geocode every city that is not already known."""
    _load()
    todo = sorted({c for c in cities if c.strip().lower() not in BUILTIN and c.strip().lower() not in _cache})
    if not todo:
        return
    sem = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(timeout=8) as client:

        async def one(city: str) -> None:
            async with sem:
                try:
                    r = await client.get(GEOCODE_URL, params={"name": city, "count": 1, "countryCode": "IN"})
                    r.raise_for_status()
                    results = r.json().get("results") or []
                    _cache[city.strip().lower()] = (
                        (results[0]["latitude"], results[0]["longitude"]) if results else None
                    )
                except (httpx.HTTPError, ValueError, KeyError):
                    pass  # try again on a later refresh

        await asyncio.gather(*(one(c) for c in todo))
    _save()
