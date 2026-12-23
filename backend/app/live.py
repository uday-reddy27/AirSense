"""Routes for the live features: stream, insights, replay, wind, ask, alerts."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import ask, db, forecast, history, insights, model, notify, places, wind
from .cpcb import IST

log = logging.getLogger("airsense")
STREAM_POLL = 5.0
MAX_STREAMS = 500
_streams = 0


def events(stamp, is_gone, poll: float = STREAM_POLL):
    """Server-sent events: one 'snapshot' per new data set, comments as heartbeat."""

    async def generate():
        global _streams
        _streams += 1
        try:
            last, quiet = None, 0.0
            yield "retry: 10000\n\n"
            while not await is_gone():
                current = stamp()
                if current and current != last:
                    last, quiet = current, 0.0
                    yield f"event: snapshot\ndata: {json.dumps({'fetched_at': current})}\n\n"
                elif quiet >= 25:
                    quiet = 0.0
                    yield ": keep-alive\n\n"
                await asyncio.sleep(poll)
                quiet += poll
        finally:
            _streams -= 1

    return generate()


class Keys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class Subscription(BaseModel):
    endpoint: str = Field(max_length=600)
    keys: Keys


class SubscribeBody(BaseModel):
    subscription: Subscription
    cities: list[str] = Field(min_length=1, max_length=12)
    threshold: int = Field(ge=50, le=500)


class UnsubscribeBody(BaseModel):
    endpoint: str = Field(max_length=600)


async def _series(city_id: str) -> list[dict]:
    try:
        return await history.series(city_id, hours=35 * 24)
    except db.errors() as exc:
        log.warning("history unavailable (%s)", type(exc).__name__)
        return []


async def _forecast(city: dict) -> list[dict]:
    if city["lat"] is None:
        return []
    try:
        return (await forecast.get_forecast(city["lat"], city["lon"]))["series"]
    except (httpx.HTTPError, ValueError):
        return []


async def _past(city: dict) -> list[dict]:
    if city["lat"] is None:
        return []
    try:
        series = await forecast.get_past(city["lat"], city["lon"])
    except (httpx.HTTPError, ValueError):
        return []
    until = datetime.now(IST).strftime("%Y-%m-%dT%H:00")
    return [p for p in series if p["t"] <= until]


def build_router(view, find_city, snapshot_value) -> APIRouter:
    """The main module owns the snapshot; these three callables give access to it."""
    router = APIRouter(prefix="/api")

    @router.get("/stream")
    async def stream(request: Request):
        if _streams >= MAX_STREAMS:
            raise HTTPException(503, "Too many live connections", headers={"Retry-After": "60"})
        return StreamingResponse(
            events(lambda: (snapshot_value() or {}).get("fetched_at"), request.is_disconnected),
            media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @router.get("/insights")
    async def city_insights(state: str = Query(max_length=80), city: str = Query(max_length=80), profile: str = Query("general", max_length=20)):
        v = await view()
        c = find_city(v, state, city)
        stations = v.stations.get(c["id"]) or (places.cached(state, city) or (None, []))[1]
        now = insights.utcnow()
        series, ahead = await asyncio.gather(_series(c["id"]), _forecast(c))

        predicted, basis = None, None
        measured = model.hourly_points(series)
        if len(measured) >= 168:
            predicted, basis = model.train(measured), "stored station history"
        if predicted is None:
            predicted, basis = model.train(model.hourly_points(await _past(c))), "modelled history (not station data)"
        return {
            "change_1h": insights.change_since(series, c["aqi"], now),
            "confidence": insights.confidence(c, stations, series, now),
            "advice": insights.advise(c["aqi"], profile),
            "best_hours": insights.best_hours(ahead, datetime.now(IST)),
            "model": {**predicted, "basis": basis} if predicted else None,
        }

    @router.get("/replay")
    async def replay(hours: int = Query(24, ge=2, le=72)):
        try:
            return {"frames": await history.frames(hours), "persistent": db.persistent()}
        except db.errors() as exc:
            log.warning("replay unavailable (%s)", type(exc).__name__)
            return {"frames": [], "persistent": db.persistent()}

    @router.get("/wind")
    async def wind_now():
        try:
            return {"arrows": await wind.current()}
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            raise HTTPException(502, "Wind provider is temporarily unavailable") from None

    @router.get("/ask")
    async def ask_airsense(q: str = Query(min_length=3, max_length=200)):
        v = await view()
        c = ask.find_city(q, v.snap["cities"])
        if not c:
            return {"answer": "Name a monitored city in your question, for example: is it safe to jog in Hyderabad at 6 pm?", "city": None}
        ahead = await _forecast(c) if ask.target_time(q, datetime.now(IST)) else []
        return {"answer": ask.answer(q, c, ahead, datetime.now(IST)), "city": c["id"]}

    @router.get("/features")
    async def features():
        return {
            "push": notify.push_enabled(), "vapid_public_key": os.getenv("VAPID_PUBLIC_KEY", "").strip() or None,
            "telegram": notify.telegram_enabled(), "persistent_history": db.persistent(),
        }

    @router.post("/push/subscribe")
    async def push_subscribe(body: SubscribeBody):
        if not notify.push_enabled():
            raise HTTPException(503, "Push alerts are not set up on this server")
        if not notify.allowed_endpoint(body.subscription.endpoint):
            raise HTTPException(422, "Unsupported push service")
        if not await notify.subscribe(body.subscription.model_dump(), body.cities, body.threshold):
            raise HTTPException(503, "Alert list is full")
        return {"ok": True}

    @router.post("/push/unsubscribe")
    async def push_unsubscribe(body: UnsubscribeBody):
        await notify.unsubscribe(body.endpoint)
        return {"ok": True}

    @router.post("/tasks/summary")
    async def morning_summary(authorization: str = Header("")):
        token = os.getenv("TASK_TOKEN", "").strip()
        if not token or not notify.telegram_enabled():
            raise HTTPException(503, "Morning summary is not set up")
        if not secrets.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "Bad token")
        v = await view()
        wanted = os.getenv("SUMMARY_CITIES", "Hyderabad,Delhi,Mumbai,Bengaluru").split(",")
        try:
            await notify.send_telegram(notify.summary_text(v.snap["national"], v.snap["cities"], wanted))
        except (httpx.HTTPError, RuntimeError):
            raise HTTPException(502, "Telegram could not be reached") from None
        return {"ok": True, "sent_at": datetime.now(timezone.utc).isoformat()}

    return router
