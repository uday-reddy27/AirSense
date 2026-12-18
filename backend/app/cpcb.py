"""Real-time AQI from CPCB via data.gov.in, normalised into stations and cities."""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import httpx

from . import geo
from .aqi import DISPLAY, canonical, category, compute_aqi

RESOURCE_URL = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
IST = timezone(timedelta(hours=5, minutes=30))
PAGE = 1000
MAX_PAGES = 20  # hard stop so a misbehaving API cannot loop forever


def parse_value(raw) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None  # "NA", "", None
    return value if value >= 0 else None


def parse_time(raw: str | None) -> datetime | None:
    for fmt in ("%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M"):
        try:
            return datetime.strptime(raw or "", fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


async def fetch_records(api_key: str) -> list[dict]:
    records: list[dict] = []
    async with httpx.AsyncClient(timeout=25, headers={"accept": "application/json"}) as client:
        for page in range(MAX_PAGES):
            r = await client.get(
                RESOURCE_URL,
                params={"api-key": api_key, "format": "json", "limit": PAGE, "offset": page * PAGE},
            )
            r.raise_for_status()
            batch = r.json().get("records") or []
            records.extend(batch)
            if len(batch) < PAGE:
                break
    return records


def build_snapshot(records: list[dict], source: str = "cpcb") -> dict:
    """Group raw pollutant rows into stations, then roll stations up to cities."""
    grouped: dict[tuple[str, str, str], dict] = {}
    for rec in records:
        pollutant = canonical(rec.get("pollutant_id"))
        value = parse_value(rec.get("pollutant_avg"))
        if pollutant is None or value is None:
            continue
        key = (str(rec.get("state", "")).strip(), str(rec.get("city", "")).strip(), str(rec.get("station", "")).strip())
        if not key[1]:
            continue
        st = grouped.setdefault(key, {"readings": {}, "updated": None, "lat": None, "lon": None})
        st["readings"][pollutant] = value
        stamp = parse_time(rec.get("last_update"))
        if stamp and (st["updated"] is None or stamp > st["updated"]):
            st["updated"] = stamp
        try:
            if rec.get("latitude") not in (None, "", "NA") and st["lat"] is None:
                st["lat"], st["lon"] = float(rec["latitude"]), float(rec["longitude"])
        except (TypeError, ValueError, KeyError):
            pass

    stations = []
    for (state, city, name), st in grouped.items():
        result = compute_aqi(st["readings"])
        stations.append(
            {
                "state": state,
                "city": city,
                "name": name,
                "lat": st["lat"],
                "lon": st["lon"],
                "updated": st["updated"].isoformat() if st["updated"] else None,
                "readings": {DISPLAY[k]: v for k, v in st["readings"].items()},
                "aqi": result["aqi"] if result else None,
                "dominant": DISPLAY[result["dominant"]] if result else None,
                **(category(result["aqi"]) if result else category(None)),
            }
        )

    by_city: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for s in stations:
        by_city[(s["state"], s["city"])].append(s)

    cities = []
    for (state, city), group in by_city.items():
        scored = [s for s in group if s["aqi"] is not None]
        if scored:
            avg = round(sum(s["aqi"] for s in scored) / len(scored))
            dominant = Counter(s["dominant"] for s in scored).most_common(1)[0][0]
        else:
            avg, dominant = None, None
        sums: dict[str, list[float]] = defaultdict(list)
        for s in group:
            for k, v in s["readings"].items():
                sums[k].append(v)
        coords = geo.lookup(city)
        located = [s for s in group if s["lat"] is not None]
        if located:
            coords = (sum(s["lat"] for s in located) / len(located), sum(s["lon"] for s in located) / len(located))
        updated = max((s["updated"] for s in group if s["updated"]), default=None)
        cities.append(
            {
                "state": state,
                "city": city,
                "id": f"{state}/{city}",
                "lat": coords[0] if coords else None,
                "lon": coords[1] if coords else None,
                "aqi": avg,
                "max_aqi": max((s["aqi"] for s in scored), default=None),
                "dominant": dominant,
                "station_count": len(group),
                "updated": updated,
                "pollutants": {k: round(sum(v) / len(v), 1) for k, v in sums.items()},
                **category(avg),
            }
        )

    cities.sort(key=lambda c: (c["aqi"] is None, -(c["aqi"] or 0)))
    stations.sort(key=lambda s: (s["aqi"] is None, -(s["aqi"] or 0)))
    scored_cities = [c for c in cities if c["aqi"] is not None]
    national = round(sum(c["aqi"] for c in scored_cities) / len(scored_cities)) if scored_cities else None

    return {
        "source": source,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "national": {"aqi": national, "cities": len(cities), "stations": len(stations), **category(national)},
        "cities": cities,
        "stations": stations,
    }


async def load_snapshot() -> dict:
    """Live CPCB snapshot, or a clearly-labelled sample when no API key is set."""
    key = os.getenv("DATA_GOV_API_KEY", "").strip()
    if not key:
        from .sample import sample_records

        snap = build_snapshot(sample_records(), source="sample")
        return snap
    records = await fetch_records(key)
    if not records:
        raise RuntimeError("CPCB feed returned no records")
    await geo.resolve_many(sorted({str(r.get("city", "")).strip() for r in records if r.get("city")}))
    return build_snapshot(records)
