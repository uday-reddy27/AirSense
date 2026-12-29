"""Latest-hour values from CPCB's own station feed (XML).

The data.gov.in feed used for the main AQI gives the 24-hour figure. This feed
also carries an hourly sub-index per pollutant, from which we work out a
"last hour" number with CPCB's rule (three pollutants, one of them PM). It is
our calculation, not an official AQI. It is an extra: any failure leaves the
main data untouched.
"""

from __future__ import annotations

import asyncio
import logging
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import httpx

from .aqi import canonical
from .cpcb import HEADERS, IST, describe, parse_time

FEED_URL = os.getenv("CPCB_HOURLY_URL", "https://airquality.cpcb.gov.in/caaqms/rss_feed")
DEADLINE = 25.0
MAX_BYTES = 5 * 1024 * 1024  # the whole country is under 1 MB
MAX_AGE = timedelta(hours=3)  # older than this is not "last hour"
log = logging.getLogger("airsense")

status: dict = {"stations": 0, "error": None}  # reported by /api/health


def station_key(name: str) -> str:
    return " ".join(str(name).replace("_", " ").lower().split())


def parse(xml: bytes, now: datetime | None = None) -> dict[str, dict]:
    """{station key: {"aqi": int, "at": ISO time}} for stations with a usable recent hour."""
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise ValueError("unexpected document type declaration")
    now = now or datetime.now(IST)
    out: dict[str, dict] = {}
    for station in ET.fromstring(xml).iter("Station"):
        at = parse_time(station.get("lastupdate"))
        if at is None or now - at > MAX_AGE:
            continue
        values: dict[str, int] = {}
        for row in station.findall("Pollutant_Index"):
            pollutant = canonical(row.get("id"))
            raw = row.get("Hourly_sub_index", "")
            if pollutant and raw.isdigit() and int(raw) <= 500:
                values[pollutant] = int(raw)
        if len(values) >= 3 and {"PM2.5", "PM10"} & values.keys():
            out[station_key(station.get("id", ""))] = {"aqi": max(values.values()), "at": at.isoformat()}
    return out


async def _download() -> bytes:
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0), headers={**HEADERS, "accept": "application/xml"}) as client:
        async with client.stream("GET", FEED_URL) as r:
            r.raise_for_status()
            body = bytearray()
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise ValueError("feed is too large")
    return bytes(body)


async def fetch() -> dict[str, dict]:
    """Never raises: an unreachable feed just means no "last hour" figures."""
    if not FEED_URL:
        return {}
    try:
        found = parse(await asyncio.wait_for(_download(), DEADLINE))
        status.update(stations=len(found), error=None if found else "no recent hourly values")
        return found
    except Exception as exc:
        reason = "no complete response within %ds" % DEADLINE if isinstance(exc, asyncio.TimeoutError) else describe(exc)
        status.update(stations=0, error=reason[:200])
        log.warning("CPCB hourly feed unavailable (%s)", reason)
        return {}


def apply(snapshot: dict, hourly: dict[str, dict]) -> dict:
    """Add last_hour / last_hour_at to CPCB stations, and their average to each city."""
    by_city: dict[tuple[str, str], list[dict]] = {}
    for s in snapshot["stations"]:
        hit = hourly.get(station_key(s["name"])) if s["source"] == "cpcb" else None
        s["last_hour"] = hit["aqi"] if hit else None
        s["last_hour_at"] = hit["at"] if hit else None
        if hit:
            by_city.setdefault((s["state"], s["city"]), []).append(hit)
    for c in snapshot["cities"]:
        hits = by_city.get((c["state"], c["city"]), [])
        c["last_hour"] = round(sum(h["aqi"] for h in hits) / len(hits)) if hits else None
        c["last_hour_at"] = max((h["at"] for h in hits), default=None)
    return snapshot
