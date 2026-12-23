"""48h history + 48h forecast per city from Open-Meteo's free air-quality API
(CAMS model, no API key). Pollutants are converted to the Indian AQI scale
with the same CPCB breakpoints used for live data."""

from __future__ import annotations

import math
import time

import httpx

from .aqi import compute_aqi, category

URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
HOURLY = "pm2_5,pm10,nitrogen_dioxide,sulphur_dioxide,carbon_monoxide,ozone"
_TTL = 3600
_store: dict[tuple[float, float], tuple[float, dict]] = {}


def build_series(payload: dict) -> list[dict]:
    h = payload.get("hourly") or {}
    times = h.get("time") or []
    series = []
    for i, t in enumerate(times):
        def at(name):
            col = h.get(name) or []
            return col[i] if i < len(col) else None

        readings = {
            "PM2.5": at("pm2_5"), "PM10": at("pm10"), "NO2": at("nitrogen_dioxide"),
            "SO2": at("sulphur_dioxide"), "OZONE": at("ozone"),
        }
        co = at("carbon_monoxide")
        if co is not None:
            readings["CO"] = co / 1000.0  # ug/m3 -> mg/m3
        result = compute_aqi({k: v for k, v in readings.items() if v is not None})
        series.append(
            {
                "t": t,
                "aqi": result["aqi"] if result else None,
                "pm25": readings["PM2.5"],
                "pm10": readings["PM10"],
            }
        )
    return series


PAST_DAYS = 60
_past: dict[tuple[float, float], tuple[float, list[dict]]] = {}


async def get_past(lat: float, lon: float) -> list[dict]:
    """Weeks of modelled hourly history, used to train the model before enough station data is stored."""
    key = (round(lat, 2), round(lon, 2))
    hit = _past.get(key)
    if hit and time.monotonic() - hit[0] < 6 * _TTL:
        return hit[1]
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.get(URL, params={"latitude": lat, "longitude": lon, "hourly": HOURLY, "past_days": PAST_DAYS, "forecast_days": 1, "timezone": "Asia/Kolkata"})
        r.raise_for_status()
        series = build_series(r.json())
    if len(_past) > 100:
        _past.clear()
    _past[key] = (time.monotonic(), series)
    return series


async def get_forecast(lat: float, lon: float) -> dict:
    key = (round(lat, 2), round(lon, 2))
    hit = _store.get(key)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(
            URL,
            params={
                "latitude": lat, "longitude": lon, "hourly": HOURLY,
                "past_days": 2, "forecast_days": 2, "timezone": "Asia/Kolkata",
            },
        )
        r.raise_for_status()
        series = build_series(r.json())
    valid = [p for p in series if p["aqi"] is not None]
    peak = max(valid, key=lambda p: p["aqi"], default=None)
    out = {
        "model": "Open-Meteo CAMS (modelled, not station data)",
        "series": series,
        "peak": {**peak, **category(peak["aqi"])} if peak else None,
    }
    if len(_store) > 500:
        _store.clear()
    _store[key] = (time.monotonic(), out)
    return out


FADE_HOURS = 12.0  # how quickly the correction wears off into the future


def calibrate(data: dict, city: dict, now_ist: str) -> dict:
    """Nudge the modelled forecast towards the station's current reading. The full
    correction applies now and fades with time; past points are left untouched.
    Returns a new dict (the cached forecast is never modified)."""
    series = data["series"]
    start = next((i for i in range(len(series) - 1, -1, -1) if series[i]["t"] <= now_ist and series[i]["aqi"]), None)
    if start is None or city.get("aqi") is None or city.get("source") not in ("cpcb", "openaq"):
        return data
    ratio = min(2.0, max(0.5, city["aqi"] / series[start]["aqi"]))
    out = list(series[:start])
    for i, point in enumerate(series[start:]):
        aqi = point["aqi"]
        if aqi is not None:
            aqi = min(500, round(aqi * (1 + (ratio - 1) * math.exp(-i / FADE_HOURS))))
        out.append({**point, "aqi": aqi})
    ahead = [p for p in out[start:] if p["aqi"] is not None]
    peak = max(ahead, key=lambda p: p["aqi"], default=None)
    return {
        **data,
        "model": data["model"] + ", adjusted to the current station reading",
        "series": out,
        "peak": {**peak, **category(peak["aqi"])} if peak else None,
    }
