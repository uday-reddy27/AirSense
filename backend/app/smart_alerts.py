"""Early warnings ("likely to cross your limit soon") and one-time "safe now"
alerts. Warnings are scored afterwards so we know how often they come true."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

import httpx

from . import db, forecast, notify
from .cpcb import IST

log = logging.getLogger("airsense")
AHEAD = 6  # hours a warning looks forward
QUIET = timedelta(hours=12)  # at most one warning per city in this window
SAFE_TTL = timedelta(hours=48)
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def _stamp(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime(STAMP)


def _parse(s: str) -> datetime:
    return datetime.strptime(s, STAMP).replace(tzinfo=timezone.utc)


def first_crossing(series: list[dict], threshold: int, now: datetime) -> datetime | None:
    """First forecast hour in the next AHEAD hours that reaches the threshold."""
    for p in series:
        at = datetime.fromisoformat(p["t"]).replace(tzinfo=IST)
        if now < at <= now + timedelta(hours=AHEAD) and p["aqi"] is not None and p["aqi"] >= threshold:
            return at
    return None


async def watch_safe(sub: dict, city_id: str, limit: int, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)

    def write(cur: db.Cursor) -> bool:
        if cur.all("SELECT COUNT(*) FROM safe_watch")[0][0] >= notify.MAX_SUBS:
            return False
        cur.run("INSERT INTO safe_watch (endpoint, city_id, sub, max_aqi, created) VALUES (?,?,?,?,?) "
                "ON CONFLICT (endpoint, city_id) DO UPDATE SET sub=excluded.sub, max_aqi=excluded.max_aqi, created=excluded.created",
                (sub["endpoint"], city_id, json.dumps(sub), limit, _stamp(now)))
        return True

    return await db.run(write)


async def _push(sub: str, title: str, body: str) -> int:
    return await asyncio.to_thread(notify._send, json.loads(sub), json.dumps({"title": title, "body": body}))


def _drop(endpoint: str, city_id: str):
    return lambda cur: cur.run("DELETE FROM safe_watch WHERE endpoint=? AND city_id=?", (endpoint, city_id))


async def send_safe(cities: dict[str, dict], now: datetime) -> int:
    rows = await db.run(lambda cur: cur.all("SELECT endpoint, city_id, sub, max_aqi, created FROM safe_watch"))
    quiet = await notify.quiet_now(now)
    sent = 0
    for endpoint, city_id, sub, limit, created in rows:
        if now - _parse(created) > SAFE_TTL:
            await db.run(_drop(endpoint, city_id))
            continue
        c = cities.get(city_id)
        if endpoint in quiet or not c or c["aqi"] is None or c["aqi"] > limit:
            continue
        status = await _push(sub, f"{c['city']} is clear now", f"AQI {c['aqi']}, at or below your {limit} limit.")
        if status in (201, 404, 410):  # delivered or gone; otherwise retry next refresh
            await db.run(_drop(endpoint, city_id))
            sent += status == 201
    return sent


async def _crossing_for(city: dict, threshold: int, now: datetime) -> datetime | None:
    try:
        data = await forecast.get_forecast(city["lat"], city["lon"])
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("warning forecast failed: %s", type(exc).__name__)
        return None
    now_ist = now.astimezone(IST).strftime("%Y-%m-%dT%H:00")
    return first_crossing(forecast.calibrate(data, city, now_ist)["series"], threshold, now)


async def send_warnings(cities: dict[str, dict], now: datetime) -> int:
    subs = await db.run(lambda cur: cur.all("SELECT endpoint, sub, cities, threshold FROM push_subs"))
    recent = set(await db.run(lambda cur: cur.all("SELECT endpoint, city_id FROM warnings WHERE made>?", (_stamp(now - QUIET),))))
    quiet = await notify.quiet_now(now)
    sent = 0
    for endpoint, sub, wanted, threshold in subs:
        if endpoint in quiet:
            continue
        for city_id in json.loads(wanted):
            c = cities.get(city_id)
            # only station cities that are still below the limit
            if (endpoint, city_id) in recent or not c or c.get("source") not in ("cpcb", "openaq") or c["aqi"] is None or c["aqi"] >= threshold or c["lat"] is None:
                continue
            at = await _crossing_for(c, threshold, now)
            if not at:
                continue
            when = at.strftime("%I %p").lstrip("0")
            if await _push(sub, f"{c['city']}: air may turn bad", f"Likely to reach AQI {threshold} around {when}. Now {c['aqi']}.") != 201:
                continue
            row = (endpoint, city_id, _stamp(now), _stamp(at + timedelta(hours=2)), threshold)
            await db.run(lambda cur: cur.run("INSERT INTO warnings (endpoint, city_id, made, deadline, threshold) VALUES (?,?,?,?,?)", row))
            sent += 1
    return sent


async def score(cities: dict[str, dict], now: datetime) -> None:
    """A warning came true if the station reached the limit before its deadline."""
    def write(cur: db.Cursor) -> None:
        for endpoint, city_id, made, threshold in cur.all("SELECT endpoint, city_id, made, threshold FROM warnings WHERE hit IS NULL AND deadline>=?", (_stamp(now),)):
            c = cities.get(city_id)
            if c and c["aqi"] is not None and c["aqi"] >= threshold:
                cur.run("UPDATE warnings SET hit=1 WHERE endpoint=? AND city_id=? AND made=?", (endpoint, city_id, made))
        cur.run("UPDATE warnings SET hit=0 WHERE hit IS NULL AND deadline<?", (_stamp(now),))
        cur.run("DELETE FROM warnings WHERE made<?", (_stamp(now - timedelta(days=60)),))

    await db.run(write)


async def report() -> dict:
    checked, came_true = (await db.run(lambda cur: cur.all("SELECT COUNT(hit), COALESCE(SUM(hit),0) FROM warnings")))[0]
    return {"checked": int(checked), "came_true": int(came_true)}


async def run(snapshot_cities: list[dict], now: datetime | None = None) -> None:
    if not notify.push_enabled():
        return
    now = now or datetime.now(timezone.utc)
    cities = {c["id"]: c for c in snapshot_cities}
    await score(cities, now)
    await send_safe(cities, now)
    await send_warnings(cities, now)
