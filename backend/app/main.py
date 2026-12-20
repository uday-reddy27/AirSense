"""AirSense API: live CPCB AQI for India plus a 48h forecast, served with the UI."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse

from . import cpcb, forecast, history
from .cache import SwrCache
from .ratelimit import RateLimiter

REFRESH_SECONDS = int(os.getenv("REFRESH_SECONDS", "600"))
STATIC_DIR = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parents[2] / "frontend" / "dist"))

RATE_LIMIT = int(os.getenv("RATE_LIMIT_PER_MIN", "120"))
limiter = RateLimiter(RATE_LIMIT)
log = logging.getLogger("airsense")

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


app = FastAPI(title="AirSense API", version="2.0.0", lifespan=lifespan, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=800)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    path = request.url.path
    if RATE_LIMIT > 0 and path.startswith("/api/") and path != "/api/health":
        fwd = request.headers.get("x-forwarded-for", "")
        ip = fwd.split(",")[0].strip() or (request.client.host if request.client else "?")
        ok, wait = limiter.allow(ip)
        if not ok:
            return JSONResponse({"detail": "Too many requests. Please slow down."}, status_code=429, headers={"Retry-After": str(wait)})
    return await call_next(request)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    path = request.url.path
    if path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path.startswith("/api/"):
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


def _find_city(snap: dict, state: str, city: str) -> dict:
    for c in snap["cities"]:
        if c["state"].lower() == state.lower() and c["city"].lower() == city.lower():
            return c
    raise HTTPException(404, "City not found")


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "snapshot_age_s": snapshot_cache.age,
        "live": bool(os.getenv("DATA_GOV_API_KEY")),
        "openaq": bool(os.getenv("OPENAQ_API_KEY")),
        "last_error": snapshot_cache.last_error,
        "source": (snapshot_cache.value or {}).get("source"),
        "notice": (snapshot_cache.value or {}).get("notice"),
    }


@app.get("/api/snapshot")
async def get_snapshot(request: Request):
    """National overview plus every city (no per-station detail)."""
    snap = await current()
    etag = f'W/"{snap["fetched_at"]}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    body = {k: snap[k] for k in ("source", "notice", "ignored_readings", "fetched_at", "national", "cities")}
    return JSONResponse(body, headers={"ETag": etag})


@app.get("/api/city")
async def get_city(state: str = Query(max_length=80), city: str = Query(max_length=80)):
    snap = await current()
    c = _find_city(snap, state, city)
    stations = [s for s in snap["stations"] if s["state"] == c["state"] and s["city"] == c["city"]]
    return {"city": c, "stations": stations, "source": snap["source"]}


@app.get("/api/forecast")
async def get_forecast(state: str = Query(max_length=80), city: str = Query(max_length=80)):
    snap = await current()
    c = _find_city(snap, state, city)
    if c["lat"] is None:
        raise HTTPException(404, "No coordinates for this city yet")
    try:
        return await forecast.get_forecast(c["lat"], c["lon"])
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Forecast provider is temporarily unavailable") from None


@app.get("/api/history")
async def get_history(state: str = Query(max_length=80), city: str = Query(max_length=80), hours: int = Query(168, ge=6, le=720)):
    """Stored hourly AQI for a city plus last-24h vs same-24h-a-week-ago."""
    snap = await current()
    c = _find_city(snap, state, city)
    return {"city": c["id"], **await history.get(c["id"], hours)}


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
