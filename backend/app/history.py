"""Hourly AQI history (see db.py for where it is stored)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import db

KEEP_DAYS = 35
UPSERT = "INSERT INTO hourly (city_id, hour, aqi, source) VALUES (?,?,?,?) ON CONFLICT (city_id, hour) DO UPDATE SET aqi=excluded.aqi, source=excluded.source"


def _hour(ts: datetime) -> str:
    return ts.replace(minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:00:00Z")


def summarise(series: list[dict], now: datetime) -> dict:
    """Last 24 h average versus the same 24 h one week earlier."""
    def avg(lo: timedelta, hi: timedelta):
        vals = [p["aqi"] for p in series if _hour(now - lo) <= p["t"] < _hour(now - hi)]
        return round(sum(vals) / len(vals)) if len(vals) >= 6 else None

    cur, prev = avg(timedelta(hours=24), timedelta(0)), avg(timedelta(hours=192), timedelta(hours=168))
    return {"last_24h": cur, "week_ago_24h": prev, "change": (cur - prev) if cur is not None and prev is not None else None}


async def record(cities: list[dict], now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    rows = [(c["id"], _hour(now), c["aqi"], c.get("source")) for c in cities if c.get("aqi") is not None and c.get("source") != "sample"]

    def write(cur: db.Cursor) -> int:  # the same hour is overwritten with the latest value
        cur.many(UPSERT, rows)
        cur.run("DELETE FROM hourly WHERE hour < ?", (_hour(now - timedelta(days=KEEP_DAYS)),))
        return len(rows)

    return await db.run(write)


async def series(city_id: str, hours: int = 168, now: datetime | None = None) -> list[dict]:
    since = _hour((now or datetime.now(timezone.utc)) - timedelta(hours=min(hours, KEEP_DAYS * 24)))
    found = await db.run(lambda cur: cur.all("SELECT hour, aqi FROM hourly WHERE city_id=? AND hour>=? ORDER BY hour", (city_id, since)))
    return [{"t": h, "aqi": a} for h, a in found]


async def get(city_id: str, hours: int = 168, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    points = await series(city_id, hours, now)
    return {"series": points, "summary": summarise(points, now)}


async def frames(hours: int = 24, now: datetime | None = None) -> list[dict]:
    """One {t, aqi: {city_id: value}} per stored hour, for the map replay."""
    since = _hour((now or datetime.now(timezone.utc)) - timedelta(hours=hours))
    found = await db.run(lambda cur: cur.all("SELECT hour, city_id, aqi FROM hourly WHERE hour>=? ORDER BY hour", (since,)))
    out: dict[str, dict[str, int]] = {}
    for hour, city_id, aqi in found:
        out.setdefault(hour, {})[city_id] = aqi
    return [{"t": t, "aqi": v} for t, v in out.items()]
