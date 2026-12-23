"""Web Push alerts and a Telegram morning summary. Both stay off until their
environment variables are set."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from urllib.parse import urlsplit

import httpx

from . import db

log = logging.getLogger("airsense")
MAX_SUBS = 2000
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com", ".notify.windows.com")


def push_enabled() -> bool:
    return bool(os.getenv("VAPID_PRIVATE_KEY", "").strip() and os.getenv("VAPID_PUBLIC_KEY", "").strip())


def telegram_enabled() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and os.getenv("TELEGRAM_CHAT_ID", "").strip())


def allowed_endpoint(url: str) -> bool:
    """Only real push services, so the server can't be made to call arbitrary hosts."""
    parts = urlsplit(url)
    host = parts.hostname or ""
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


async def unsubscribe(endpoint: str) -> None:
    await db.run(lambda cur: cur.run("DELETE FROM push_subs WHERE endpoint=?", (endpoint,)))


def newly_above(cities: list[str], threshold: int, above: set[str], aqi: dict[str, int]) -> tuple[list[str], set[str]]:
    """Cities that just crossed the threshold, and the set now above it."""
    now = {c for c in cities if aqi.get(c, -1) >= threshold} | {c for c in above if c not in aqi and c in cities}
    return sorted(now - above), now


def _send(sub: dict, payload: str) -> int:
    from pywebpush import WebPushException, webpush

    try:
        webpush(sub, payload, vapid_private_key=os.environ["VAPID_PRIVATE_KEY"].strip(),
                vapid_claims={"sub": os.getenv("VAPID_SUBJECT", "mailto:admin@example.com")}, timeout=10, ttl=3600)
        return 201
    except WebPushException as exc:
        return exc.response.status_code if exc.response is not None else 0


async def send_alerts(snapshot_cities: list[dict]) -> int:
    if not push_enabled():
        return 0
    aqi = {c["id"]: c["aqi"] for c in snapshot_cities if c["aqi"] is not None}
    rows = await db.run(lambda cur: cur.all("SELECT endpoint, sub, cities, threshold, above FROM push_subs"))
    sent = 0
    for endpoint, sub, cities, threshold, above in rows:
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


def summary_text(national: dict, cities: list[dict], wanted: list[str]) -> str:
    lines = [f"AirSense morning summary. India average AQI {national['aqi']} ({national['label']})."]
    by_name = {c["city"].lower(): c for c in cities}
    for name in wanted:
        if (c := by_name.get(name.strip().lower())) and c["aqi"] is not None:
            lines.append(f"{c['city']}: {c['aqi']} ({c['label']})" + (", modelled" if c["source"] == "modelled" else ""))
    return "\n".join(lines)


async def send_telegram(text: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              json={"chat_id": os.environ["TELEGRAM_CHAT_ID"].strip(), "text": text})
    if r.status_code != 200:  # never log the URL: it contains the token
        raise RuntimeError(f"Telegram rejected the message (HTTP {r.status_code})")
