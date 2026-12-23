"""Keeps score: saves forecasts for a few cities, then fills in what the station
actually read, so the site can show real error figures.

Time is bucketed by UTC hour. An IST forecast point sits at :30 past a UTC
hour, so each bucket maps to exactly one forecast point."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

import httpx

from . import db, forecast
from .cpcb import IST

log = logging.getLogger("airsense")
LEADS = (1, 3, 6, 12, 24)  # hours ahead
KEEP_DAYS = 60
MIN_SAMPLES = 24  # below this an average error would be mostly noise
FRESH = timedelta(hours=2)
DEFAULT_CITIES = "Delhi,Mumbai,Bengaluru,Chennai,Kolkata,Hyderabad,Pune,Ahmedabad,Jaipur,Lucknow"


def _bucket(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00:00Z")


def _point_time(bucket_start: datetime) -> str:
    return (bucket_start + timedelta(minutes=30)).astimezone(IST).strftime("%Y-%m-%dT%H:00")


def fresh_station_cities(cities: list[dict], now: datetime) -> list[dict]:
    """Tracked cities with a recent real reading; stale values would distort the score."""
    wanted = {n.strip().lower() for n in os.getenv("ACCURACY_CITIES", DEFAULT_CITIES).split(",") if n.strip()}
    out = []
    for c in cities:
        if c["city"].lower() not in wanted or c.get("source") not in ("cpcb", "openaq") or c.get("aqi") is None or c.get("lat") is None:
            continue
        try:
            if now - datetime.fromisoformat(c["updated"]) <= FRESH:
                out.append(c)
        except (KeyError, TypeError, ValueError):
            continue
    return out


def predictions(data: dict, city: dict, start: datetime) -> list[tuple]:
    """Rows (city, made, lead, target, station_now, model, adjusted) for one city."""
    adjusted = forecast.calibrate(data, city, _point_time(start))
    raw = {p["t"]: p["aqi"] for p in data["series"]}
    adj = {p["t"]: p["aqi"] for p in adjusted["series"]}
    rows = []
    for lead in LEADS:
        target = start + timedelta(hours=lead)
        key = _point_time(target)
        if raw.get(key) is not None and adj.get(key) is not None:
            rows.append((city["id"], _bucket(start), lead, _bucket(target), city["aqi"], raw[key], adj[key]))
    return rows


async def update(cities: list[dict], now: datetime | None = None) -> int:
    """Record outcomes for this hour, then save this hour's forecasts once."""
    now = now or datetime.now(timezone.utc)
    start = now.replace(minute=0, second=0, microsecond=0)
    current = fresh_station_cities(cities, now)
    hour = _bucket(start)
    done = {r[0] for r in await db.run(lambda cur: cur.all("SELECT DISTINCT city_id FROM forecast_log WHERE made=?", (hour,)))}
    rows: list[tuple] = []
    for c in current:
        if c["id"] in done:
            continue
        try:
            rows += predictions(await forecast.get_forecast(c["lat"], c["lon"]), c, start)
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("accuracy forecast failed: %s", type(exc).__name__)

    def write(cur: db.Cursor) -> int:
        for c in current:
            cur.run("UPDATE forecast_log SET actual=? WHERE city_id=? AND target=?", (c["aqi"], c["id"], hour))
        cur.many("INSERT INTO forecast_log (city_id, made, lead, target, station_now, model, adjusted) VALUES (?,?,?,?,?,?,?) "
                 "ON CONFLICT (city_id, made, lead) DO NOTHING", rows)
        cur.run("DELETE FROM forecast_log WHERE made < ?", (_bucket(now - timedelta(days=KEEP_DAYS)),))
        return len(rows)

    return await db.run(write)


async def report() -> dict:
    """Mean absolute error per lead time, all three methods on the same rows."""
    found = await db.run(lambda cur: cur.all(
        "SELECT lead, COUNT(*), AVG(ABS(model - actual)), AVG(ABS(adjusted - actual)), AVG(ABS(station_now - actual)) "
        "FROM forecast_log WHERE actual IS NOT NULL GROUP BY lead ORDER BY lead"))
    by_lead = {r[0]: r[1:] for r in found}
    out = []
    for lead in LEADS:
        n, model, adjusted, same = by_lead.get(lead, (0, None, None, None))
        ready = n >= MIN_SAMPLES
        out.append({
            "lead": lead, "samples": n,
            "model": round(float(model), 1) if ready else None,
            "adjusted": round(float(adjusted), 1) if ready else None,
            "same_as_now": round(float(same), 1) if ready else None,
        })
    return {"leads": out, "min_samples": MIN_SAMPLES}
