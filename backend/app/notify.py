"""Web Push alerts. Off until the VAPID environment variables are set."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit


from . import db
from .cpcb import IST

log = logging.getLogger("airsense")
MAX_SUBS = 2000
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com", ".notify.windows.com")


def push_enabled() -> bool:
    return bool(os.getenv("VAPID_PRIVATE_KEY", "").strip() and os.getenv("VAPID_PUBLIC_KEY", "").strip())


def allowed_endpoint(url: str) -> bool:
    """Only real push services, so the server can't be made to call arbitrary hosts."""
    # Python's urlsplit and the HTTP library disagree about "\\", so an address like
    # https://evil.example\\@fcm.googleapis.com would pass a host check and still go to
    # evil.example. Accept only a plain "host" or "host:443" before the path.
    if "\\" in url or any(c <= " " for c in url):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return False
    if not re.fullmatch(r"[a-z0-9.-]+", host) or parts.netloc.lower() not in (host, f"{host}:443"):
        return False
    return parts.scheme == "https" and any(host == h or (h.startswith(".") and host.endswith(h)) for h in PUSH_HOSTS)


async def subscribe(sub: dict, cities: list[str], threshold: int) -> bool:
    def write(cur: db.Cursor) -> bool:
        exists = cur.all("SELECT 1 FROM push_subs WHERE endpoint=?", (sub["endpoint"],))
        if not exists and cur.all("SELECT COUNT(*) FROM push_subs")[0][0] >= MAX_SUBS:
            return False
        cur.run(
            "INSERT INTO push_subs (endpoint, sub, cities, threshold) VALUES (?,?,?,?) "
            "ON CONFLICT (endpoint) DO UPDATE SET sub=excluded.sub, cities=excluded.cities, threshold=excluded.threshold",
            (sub["endpoint"], json.dumps(sub), json.dumps(cities), threshold),
        )
        return True

    return await db.run(write)


def in_quiet(start: int, end: int, hour: int) -> bool:
    """Whether an IST hour falls in [start, end); the window may cross midnight."""
    return start <= hour < end if start < end else hour >= start or hour < end


async def quiet_now(now: datetime | None = None) -> set[str]:
    """Endpoints that asked not to be disturbed at this hour."""
    hour = (now or datetime.now(timezone.utc)).astimezone(IST).hour
    rows = await db.run(lambda cur: cur.all("SELECT endpoint, start_hour, end_hour FROM quiet"))
    return {endpoint for endpoint, start, end in rows if in_quiet(start, end, hour)}


async def set_quiet(endpoint: str, start: int | None, end: int | None) -> None:
    def write(cur: db.Cursor) -> None:
        had = cur.all("SELECT 1 FROM quiet WHERE endpoint=?", (endpoint,))
        cur.run("DELETE FROM quiet WHERE endpoint=?", (endpoint,))
        room = had or cur.all("SELECT COUNT(*) FROM quiet")[0][0] < MAX_SUBS
        if room and start is not None and end is not None and start != end:
            cur.run("INSERT INTO quiet (endpoint, start_hour, end_hour) VALUES (?,?,?)", (endpoint, start, end))

    await db.run(write)


async def status(endpoint: str) -> dict:
    """What this device is signed up for."""
    def read(cur: db.Cursor) -> dict:
        subs = cur.all("SELECT cities, threshold FROM push_subs WHERE endpoint=?", (endpoint,))
        safe = cur.all("SELECT city_id, max_aqi FROM safe_watch WHERE endpoint=? ORDER BY city_id", (endpoint,))
        quiet = cur.all("SELECT start_hour, end_hour FROM quiet WHERE endpoint=?", (endpoint,))
        return {
            "cities": json.loads(subs[0][0]) if subs else [],
            "threshold": subs[0][1] if subs else None,
            "safe": [{"city": c, "max_aqi": m} for c, m in safe],
            "quiet": {"start": quiet[0][0], "end": quiet[0][1]} if quiet else None,
        }

    return await db.run(read)


async def cancel_safe(endpoint: str, city_id: str) -> None:
    await db.run(lambda cur: cur.run("DELETE FROM safe_watch WHERE endpoint=? AND city_id=?", (endpoint, city_id)))


async def unsubscribe(endpoint: str) -> None:
    """Turn city alerts off. Quiet hours go too, unless a one-time alert still needs them."""
    def write(cur: db.Cursor) -> None:
        cur.run("DELETE FROM push_subs WHERE endpoint=?", (endpoint,))
        if not cur.all("SELECT 1 FROM safe_watch WHERE endpoint=?", (endpoint,)):
            cur.run("DELETE FROM quiet WHERE endpoint=?", (endpoint,))

    await db.run(write)


async def forget(endpoint: str) -> None:
    """Delete everything stored about one device: alerts, one-time watches,
    warning records and quiet hours."""
    def write(cur: db.Cursor) -> None:
        for table in ("push_subs", "safe_watch", "warnings", "quiet"):
            cur.run(f"DELETE FROM {table} WHERE endpoint=?", (endpoint,))

    await db.run(write)


def newly_above(cities: list[str], threshold: int, above: set[str], aqi: dict[str, int]) -> tuple[list[str], set[str]]:
    """Cities that just crossed the threshold, and the set now above it."""
    now = {c for c in cities if aqi.get(c, -1) >= threshold} | {c for c in above if c not in aqi and c in cities}
    return sorted(now - above), now


def _send(sub: dict, payload: str) -> int:
    from pywebpush import WebPushException, webpush

    if not allowed_endpoint(str(sub.get("endpoint", ""))):
        return 410  # stored before the check was tightened: callers delete it
    try:
        webpush(sub, payload, vapid_private_key=os.environ["VAPID_PRIVATE_KEY"].strip(),
                vapid_claims={"sub": os.getenv("VAPID_SUBJECT", "mailto:admin@example.com")}, timeout=10, ttl=3600)
        return 201
    except WebPushException as exc:
        return exc.response.status_code if exc.response is not None else 0


TEST_GAP = 30  # seconds between test notifications to one device
_tested: dict[str, float] = {}


async def send_test(sub: dict) -> int | None:
    """Push a fixed message now. Returns the push service status, None if asked too soon."""
    now = time.monotonic()
    for key, at in list(_tested.items()):
        if now - at >= TEST_GAP:
            del _tested[key]
    if sub["endpoint"] in _tested or len(_tested) >= MAX_SUBS:
        return None
    _tested[sub["endpoint"]] = now
    payload = json.dumps({"title": "AirSense test", "body": "Notifications are working on this device."})
    try:
        status = await asyncio.to_thread(_send, sub, payload)
    except Exception as exc:  # bad VAPID key, network failure
        log.warning("test push failed: %s", type(exc).__name__)
        return 0
    if status != 201:
        log.warning("test push failed with status %s", status)
    return status


async def send_alerts(snapshot_cities: list[dict]) -> int:
    if not push_enabled():
        return 0
    aqi = {c["id"]: c["aqi"] for c in snapshot_cities if c["aqi"] is not None}
    rows = await db.run(lambda cur: cur.all("SELECT endpoint, sub, cities, threshold, above FROM push_subs"))
    quiet = await quiet_now()
    sent = 0
    for endpoint, sub, cities, threshold, above in rows:
        if endpoint in quiet:
            continue  # state untouched, so it is sent afterwards if still above
        crossed, now = newly_above(json.loads(cities), threshold, set(json.loads(above or "[]")), aqi)
        if crossed:
            body = ", ".join(f"{c.split('/', 1)[1]} {aqi[c]}" for c in crossed)
            status = await asyncio.to_thread(_send, json.loads(sub), json.dumps({"title": f"AQI above {threshold}", "body": body}))
            if status in (404, 410):
                await unsubscribe(endpoint)
                continue
            if status != 201:
                log.warning("push failed with status %s", status)
                continue  # leave state unchanged so it is retried
            sent += 1
        await db.run(lambda cur: cur.run("UPDATE push_subs SET above=? WHERE endpoint=?", (json.dumps(sorted(now)), endpoint)))
    return sent
