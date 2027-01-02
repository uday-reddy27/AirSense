"""AirSense API: live CPCB AQI for India plus a 48h forecast, served with the UI."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import accuracy, cpcb, db, forecast, history, last_hour, live, notify, openaq, places, smart_alerts
from . import schemas as S
from .cpcb import IST
from .cache import SwrCache
from .ratelimit import RateLimiter
from .security import BodyLimit, HideQuery, security_headers

REFRESH_SECONDS = int(os.getenv("REFRESH_SECONDS", "600"))
STATIC_DIR = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parents[2] / "frontend" / "dist"))

RATE_LIMIT = int(os.getenv("RATE_LIMIT_PER_MIN", "120"))
limiter = RateLimiter(RATE_LIMIT)
# Tighter limits for routes that write to the database or call other services.
STRICT = {prefix: RateLimiter(limit) for prefix, limit in (("/api/push/", 30), ("/api/lookup", 20), ("/api/client-error", 10))}
log = logging.getLogger("airsense")
logging.getLogger("uvicorn.access").addFilter(HideQuery())

snapshot_cache: SwrCache[dict] = SwrCache(cpcb.load_snapshot, ttl=REFRESH_SECONDS, stale_ttl=6 * 3600)


async def _refresher() -> None:
    """Keep the snapshot warm so user requests never wait on CPCB."""
    while True:
        await snapshot_cache.warm(force=True)
        snap = snapshot_cache.value
        if snap and snap.get("source") != "sample":
            try:
                await history.record(snap["cities"])
            except Exception as exc:  # history is a bonus; never break the refresher
                log.warning("history write failed: %s", type(exc).__name__)
            if snap.get("source") == "cpcb":
                try:
                    await accuracy.update(snap["cities"])
                except Exception as exc:
                    log.warning("accuracy tracking failed: %s", type(exc).__name__)
            try:
                await notify.send_alerts(snap["cities"])
            except Exception as exc:
                log.warning("push alerts failed: %s", type(exc).__name__)
            if snap.get("source") == "cpcb":
                try:
                    await smart_alerts.run(snap["cities"])
                except Exception as exc:
                    log.warning("smart alerts failed: %s", type(exc).__name__)
        # While we only have fallback data, keep re-trying the real CPCB feed sooner.
        done = snap is not None and snap.get("source") in ("cpcb", "sample")
        await asyncio.sleep(REFRESH_SECONDS if done else (120 if snap else 30))


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_refresher())
    try:
        yield
    finally:
        task.cancel()


VERSION = "3.0.0"

app = FastAPI(title="AirSense API", version=VERSION, description="Live India AQI (CPCB, OpenAQ, modelled), forecast and history.", lifespan=lifespan, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=800)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in os.getenv("CORS_ORIGINS", "").split(",") if o],  # the site is same-origin
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "If-None-Match"],
)
app.add_middleware(BodyLimit, limit=32 * 1024)


def client_ip(request: Request) -> str:
    """X-Forwarded-For is whatever the visitor sends plus what proxies append, so
    it can't identify anyone. Cloudflare (in front of every Render service)
    overwrites CF-Connecting-IP with the real address."""
    return request.headers.get("cf-connecting-ip", "").strip() or (request.client.host if request.client else "?")


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    path = request.url.path
    if RATE_LIMIT > 0 and path.startswith("/api/") and path != "/api/health":
        who = client_ip(request)
        ok, wait = limiter.allow(who)
        for prefix, strict in STRICT.items():
            if ok and path.startswith(prefix):
                ok, wait = strict.allow(who)
        if not ok:
            return JSONResponse({"detail": "Too many requests. Please slow down."}, status_code=429, headers={"Retry-After": str(wait)})
    return await call_next(request)


@app.middleware("http")
async def headers(request: Request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    given = request.headers.get("x-request-id", "")
    response.headers["X-Request-ID"] = given if re.fullmatch(r"[A-Za-z0-9-]{1,64}", given) else uuid.uuid4().hex[:12]
    response.headers["Server-Timing"] = "app;dur=%.1f" % ((time.perf_counter() - t0) * 1000)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    path = request.url.path
    for name, value in security_headers(path).items():
        response.headers.setdefault(name, value)
    if path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:  # API, index.html, sw.js, manifest: always revalidate so a new deploy shows at once
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


FIRST_LOAD_WAIT = float(os.getenv("FIRST_LOAD_WAIT", "20"))


async def current() -> dict:
    """Return the snapshot, but never hold a visitor for long: if the first
    load is still running, answer 503 + Retry-After and let it finish in the
    background (shield) so the next poll finds it ready."""
    try:
        return await asyncio.wait_for(asyncio.shield(snapshot_cache.get()), FIRST_LOAD_WAIT)
    except asyncio.TimeoutError:
        raise HTTPException(503, "Fetching live CPCB data. The first load can take up to a minute.", headers={"Retry-After": "5"}) from None
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        raise HTTPException(503, f"Air quality feed is temporarily unavailable ({type(exc).__name__})", headers={"Retry-After": "10"}) from None


class View:
    """Per-snapshot derived data, built once per refresh instead of per request."""

    def __init__(self, snap: dict):
        self.snap = snap
        self.by_name = {(c["state"].lower(), c["city"].lower()): c for c in snap["cities"]}
        self.stations: dict[str, list[dict]] = {}
        for s in snap["stations"]:
            self.stations.setdefault(f'{s["state"]}/{s["city"]}', []).append(s)
        self.etag = f'W/"{snap["fetched_at"]}"'
        keys = ("source", "notice", "ignored_readings", "fetched_at", "national", "cities")
        self.body = JSONResponse({k: snap[k] for k in keys}).body  # serialised once, reused by every poll
        self.located = [c for c in snap["cities"] if c["lat"] is not None and c["aqi"] is not None]


_view: View | None = None


async def view() -> View:
    global _view
    snap = await current()
    if _view is None or _view.snap is not snap:
        _view = View(snap)
    return _view


def _find_city(v: View, state: str, city: str) -> dict:
    if found := v.by_name.get((state.lower(), city.lower())):
        return found
    if place := places.cached(state, city):
        return place[0]
    raise HTTPException(404, "City not found")


def reading_age(snap: dict | None, now: datetime | None = None) -> float | None:
    """Seconds since the newest CPCB reading; a fetch can succeed with old data."""
    times = []
    for c in (snap or {}).get("cities", []):
        if c.get("source") == "cpcb" and c.get("updated"):
            times.append(datetime.fromisoformat(c["updated"].replace("Z", "+00:00")))
    if not times:
        return None
    newest = max(times)
    if newest.tzinfo is None:
        newest = newest.replace(tzinfo=IST)
    return max(0.0, ((now or datetime.now(IST)) - newest).total_seconds())


class ClientError(BaseModel):
    message: str = Field(max_length=300)
    stack: str = Field(default="", max_length=2000)
    page: str = Field(default="", max_length=200)


@app.post("/api/client-error", status_code=204)
async def client_error(body: ClientError):
    """Screen crashes would otherwise only exist in the visitor's console. %r keeps
    visitor-supplied text on one log line."""
    log.warning("client error on %r: %r %r", body.page, body.message, body.stack)
    return Response(status_code=204)


@app.get("/api/health", response_model=S.Health)
async def health():
    return {
        "reading_age_s": reading_age(snapshot_cache.value),
        "version": VERSION,
        "openaq_units": openaq.units_seen,
        "last_hour_stations": last_hour.status["stations"],
        "last_hour_error": last_hour.status["error"],
        "status": "ok",
        "snapshot_age_s": snapshot_cache.age,
        "live": bool(os.getenv("DATA_GOV_API_KEY")),
        "openaq": bool(os.getenv("OPENAQ_API_KEY")),
        "last_error": snapshot_cache.last_error,
        "source": (snapshot_cache.value or {}).get("source"),
        "notice": (snapshot_cache.value or {}).get("notice"),
    }


@app.get("/api/snapshot", response_model=S.Snapshot, responses={304: {"description": "Not modified"}, 503: {"model": S.ErrorBody}})
async def get_snapshot(request: Request):
    """National overview plus every city. ETag-aware, body is pre-serialised."""
    v = await view()
    if request.headers.get("if-none-match") == v.etag:
        return Response(status_code=304, headers={"ETag": v.etag})
    return Response(v.body, media_type="application/json", headers={"ETag": v.etag})


@app.get("/api/stations")
async def get_stations(request: Request):
    """Every measured station with a location, for the station map."""
    v = await view()
    if request.headers.get("if-none-match") == v.etag:
        return Response(status_code=304, headers={"ETag": v.etag})
    keys = ("state", "city", "name", "lat", "lon", "aqi", "updated")
    rows = [{k: s[k] for k in keys} for s in v.snap["stations"] if s["source"] != "modelled" and s["lat"] is not None and s["aqi"] is not None]
    return JSONResponse({"stations": rows}, headers={"ETag": v.etag})


@app.get("/api/city", response_model=S.CityDetail, responses={404: {"model": S.ErrorBody}})
async def get_city(state: str = Query(max_length=80), city: str = Query(max_length=80)):
    v = await view()
    c = _find_city(v, state, city)
    stations = v.stations.get(c["id"])
    if stations is None and (place := places.cached(state, city)):
        return {"city": c, "stations": place[1], "source": "modelled"}
    return {"city": c, "stations": stations or [], "source": v.snap["source"]}


@app.get("/api/forecast", response_model=S.Forecast, responses={404: {"model": S.ErrorBody}, 502: {"model": S.ErrorBody}})
async def get_forecast(state: str = Query(max_length=80), city: str = Query(max_length=80)):
    c = _find_city(await view(), state, city)
    if c["lat"] is None:
        raise HTTPException(404, "No coordinates for this city yet")
    try:
        data = await forecast.get_forecast(c["lat"], c["lon"])
        return forecast.calibrate(data, c, datetime.now(IST).strftime("%Y-%m-%dT%H:00"))
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Forecast provider is temporarily unavailable") from None


@app.get("/api/lookup", response_model=S.City, responses={404: {"model": S.ErrorBody}, 502: {"model": S.ErrorBody}})
async def lookup_place(q: str = Query(min_length=3, max_length=60)):
    """Any Indian town: the monitored city if there is one, else a modelled estimate."""
    v = await view()
    try:
        hit = await places.geocode(q.strip())
        if not hit:
            raise HTTPException(404, "No town in India matches that name")
        name, state, lat, lon = hit
        if known := v.by_name.get((state.lower(), name.lower())):
            return known
        city = await places.estimate(name, state, lat, lon)
    except (httpx.HTTPError, ValueError, KeyError, RuntimeError):
        raise HTTPException(502, "Lookup provider is temporarily unavailable") from None
    if not city:
        raise HTTPException(404, "No estimate is available for that place")
    return city


@app.get("/api/nearest", response_model=S.Nearest, responses={404: {"model": S.ErrorBody}})
async def get_nearest(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180), max_km: float = Query(150, gt=0, le=1000)):
    """Closest city with data to a point (powers 'Near me'). Prefers measured over modelled when within 15 km of each other."""
    v = await view()
    ranked = sorted(((openaq.km(lat, lon, c["lat"], c["lon"]), c) for c in v.located), key=lambda t: t[0])
    if not ranked or ranked[0][0] > max_km:
        raise HTTPException(404, "No monitored city within %d km" % max_km)
    best = ranked[0]
    for d, c in ranked[1:4]:
        if best[1]["source"] == "modelled" and c["source"] != "modelled" and d - best[0] <= 15:
            best = (d, c)
            break
    return {"city": best[1], "distance_km": round(best[0], 1)}


@app.get("/api/history", response_model=S.History, responses={404: {"model": S.ErrorBody}})
async def get_history(state: str = Query(max_length=80), city: str = Query(max_length=80), hours: int = Query(168, ge=6, le=720)):
    """Stored hourly AQI for a city plus last-24h vs same-24h-a-week-ago."""
    c = _find_city(await view(), state, city)
    try:
        return {"city": c["id"], **await history.get(c["id"], hours)}
    except db.errors() as exc:  # history is optional: report "no data yet" instead of a 500
        log.warning("history unavailable (%s: %s)", type(exc).__name__, exc)
        return {"city": c["id"], "series": [], "summary": {"last_24h": None, "week_ago_24h": None, "change": None}}


app.include_router(live.build_router(view, _find_city, lambda: snapshot_cache.value, client_ip))

# ---- Frontend (single-container deploy) -------------------------------------

if STATIC_DIR.exists():

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        target = (STATIC_DIR / path).resolve()
        if path and target.is_file() and STATIC_DIR.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})
