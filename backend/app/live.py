"""Routes for the live features: stream, insights, replay, wind, ask, alerts."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections import Counter
from datetime import datetime
from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .cache import SwrCache
from . import accuracy, ask, db, forecast, history, insights, model, notify, places, smart_alerts, wind
from .cpcb import IST

log = logging.getLogger("airsense")
STREAM_POLL = 5.0
MAX_STREAMS = 500
MAX_STREAMS_PER_IP = 20  # generous: many phones share one mobile-network address
_streams = 0
_by_ip: Counter[str] = Counter()


def events(stamp, is_gone, poll: float = STREAM_POLL, who: str = ""):
    """Server-sent events: one 'snapshot' per new data set, comments as heartbeat."""

    async def generate():
        global _streams
        _streams += 1
        _by_ip[who] += 1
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
            _by_ip[who] -= 1
            if _by_ip[who] <= 0:
                del _by_ip[who]

    return generate()


class Keys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class Subscription(BaseModel):
    endpoint: str = Field(max_length=600)
    keys: Keys


class SubscribeBody(BaseModel):
    subscription: Subscription
    cities: list[Annotated[str, Field(max_length=170)]] = Field(min_length=1, max_length=12)
    threshold: int = Field(ge=50, le=500)


class TestBody(BaseModel):
    subscription: Subscription


class QuietBody(BaseModel):
    endpoint: str = Field(max_length=600)
    start: int | None = Field(default=None, ge=0, le=23)
    end: int | None = Field(default=None, ge=0, le=23)


class CancelSafeBody(BaseModel):
    endpoint: str = Field(max_length=600)
    city: str = Field(max_length=170)


class SafeBody(BaseModel):
    subscription: Subscription
    city: str = Field(max_length=170)
    max_aqi: int = Field(100, ge=50, le=300)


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
        data = await forecast.get_forecast(city["lat"], city["lon"])
        return forecast.calibrate(data, city, datetime.now(IST).strftime("%Y-%m-%dT%H:00"))["series"]
    except (httpx.HTTPError, ValueError):
        return []


def build_router(view, find_city, snapshot_value, client_ip) -> APIRouter:
    """The main module owns the snapshot; these callables give access to it."""
    router = APIRouter(prefix="/api")

    @router.get("/stream")
    async def stream(request: Request):
        who = client_ip(request)
        if _streams >= MAX_STREAMS or _by_ip[who] >= MAX_STREAMS_PER_IP:
            raise HTTPException(503, "Too many live connections", headers={"Retry-After": "60"})
        return StreamingResponse(
            events(lambda: (snapshot_value() or {}).get("fetched_at"), request.is_disconnected, who=who),
            media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    trained: dict[str, tuple] = {}

    @router.get("/insights")
    async def city_insights(state: str = Query(max_length=80), city: str = Query(max_length=80), profile: str = Query("general", max_length=20)):
        v = await view()
        c = find_city(v, state, city)
        stations = v.stations.get(c["id"]) or (places.cached(state, city) or (None, []))[1]
        now = insights.utcnow()
        series, ahead = await asyncio.gather(_series(c["id"]), _forecast(c))

        predicted, basis = None, None
        # history of a modelled city is itself modelled, so it never counts as station data
        measured = model.hourly_points(series) if c["source"] != "modelled" else []
        if len(measured) >= 168:
            # Training costs CPU, so reuse the result until a new reading arrives.
            key = (len(measured), measured[-1])
            if trained.get(c["id"], (None,))[0] != key:
                if len(trained) >= 800:
                    trained.clear()
                trained[c["id"]] = (key, await asyncio.to_thread(model.train, measured))
            predicted, basis = trained[c["id"]][1], "stored station history"
        return {
            "change_1h": insights.change_since(series, c["aqi"], now),
            "confidence": insights.confidence(c, stations, series, now),
            "advice": insights.advise(c["aqi"], profile),
            "best_hours": insights.best_hours(ahead, datetime.now(IST)),
            "model": {**predicted, "basis": basis} if predicted else None,
        }

    replays: dict[int, SwrCache] = {}  # at most one per allowed "hours" value

    @router.get("/replay")
    async def replay(hours: int = Query(24, ge=2, le=72)):
        # Every visitor asks for this: read the database once a minute, not once per visit.
        if hours not in replays:
            replays[hours] = SwrCache(lambda: history.frames(hours), ttl=60, stale_ttl=600)
        try:
            frames = await replays[hours].get()
            if not frames:
                del replays[hours]  # nothing yet: ask again next time
            return {"frames": frames, "persistent": db.persistent()}
        except db.errors() as exc:
            log.warning("replay unavailable (%s)", type(exc).__name__)
            return {"frames": [], "persistent": db.persistent()}

    async def load_scores() -> dict:
        return {**await accuracy.report(), "warnings": await smart_alerts.report()}

    # The figures change slowly and the database can be slow to wake: answer from memory.
    scores: SwrCache[dict] = SwrCache(load_scores, ttl=600, stale_ttl=24 * 3600)

    @router.get("/accuracy")
    async def forecast_accuracy():
        try:
            return await scores.get()
        except db.errors() as exc:
            log.warning("accuracy unavailable (%s)", type(exc).__name__)
            raise HTTPException(503, "Accuracy figures are unavailable right now") from None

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
            "persistent_history": db.persistent(),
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

    @router.post("/push/test")
    async def push_test(body: TestBody):
        if not notify.push_enabled():
            raise HTTPException(503, "Push alerts are not set up on this server")
        if not notify.allowed_endpoint(body.subscription.endpoint):
            raise HTTPException(422, "Unsupported push service")
        status = await notify.send_test(body.subscription.model_dump())
        if status is None:
            raise HTTPException(429, "Wait 30 seconds before sending another test")
        return {"ok": status in (200, 201, 202), "status": status}

    @router.post("/push/status")
    async def push_status(body: UnsubscribeBody):
        return await notify.status(body.endpoint)

    @router.post("/push/quiet")
    async def push_quiet(body: QuietBody):
        if not notify.allowed_endpoint(body.endpoint):
            raise HTTPException(422, "Unsupported push service")
        await notify.set_quiet(body.endpoint, body.start, body.end)
        return {"ok": True}

    @router.post("/push/safe/cancel")
    async def push_safe_cancel(body: CancelSafeBody):
        await notify.cancel_safe(body.endpoint, body.city)
        return {"ok": True}

    @router.post("/push/safe")
    async def push_safe(body: SafeBody):
        if not notify.push_enabled():
            raise HTTPException(503, "Push alerts are not set up on this server")
        if not notify.allowed_endpoint(body.subscription.endpoint):
            raise HTTPException(422, "Unsupported push service")
        v = await view()
        if not any(c["id"] == body.city for c in v.snap["cities"]):
            raise HTTPException(404, "Only monitored cities can be watched")
        if not await smart_alerts.watch_safe(body.subscription.model_dump(), body.city, body.max_aqi):
            raise HTTPException(503, "Alert list is full")
        return {"ok": True}

    @router.post("/push/unsubscribe")
    async def push_unsubscribe(body: UnsubscribeBody):
        await notify.unsubscribe(body.endpoint)
        return {"ok": True}

    @router.post("/push/forget")
    async def push_forget(body: UnsubscribeBody):
        """The "delete my data" button: removes every row held for this device."""
        await notify.forget(body.endpoint)
        return {"ok": True}

    return router
