"""48h history + 48h forecast per city from Open-Meteo's free air-quality API
(CAMS model, no API key). Pollutants are converted to the Indian AQI scale
with the same CPCB breakpoints used for live data."""

from __future__ import annotations

import math
import time
from datetime import datetime

import httpx

from .aqi import compute_aqi, category
from .cpcb import IST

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
    try:  # CPCB readings arrive late: compare the model at the hour the reading was taken
        now_ist = min(now_ist, datetime.fromisoformat(city["updated"]).astimezone(IST).strftime("%Y-%m-%dT%H:00"))
    except (KeyError, TypeError, ValueError):
        pass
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


DAMPING = 0.5  # share of the model's expected change that is applied; not yet tuned on real data


def _day_mean(series: list[dict], i: int) -> float | None:
    """Average of the modelled values in the 24 hours ending at series[i]."""
    values = [p["aqi"] for p in series[max(0, i - 23): i + 1] if p["aqi"] is not None]
    return sum(values) / len(values) if len(values) >= 12 else None


def station_outlook(data: dict, city: dict, now_ist: str) -> list[dict]:
    """Forecast of the station's own 24-hour figure: the current reading, moved by
    how much the model's 24-hour average is expected to change. Unlike
    calibrate(), this is comparable with what CPCB will publish later."""
    series = data["series"]
    try:  # start from the hour the reading was taken
        now_ist = min(now_ist, datetime.fromisoformat(city["updated"]).astimezone(IST).strftime("%Y-%m-%dT%H:00"))
    except (KeyError, TypeError, ValueError):
        pass
    start = next((i for i in range(len(series) - 1, -1, -1) if series[i]["t"] <= now_ist and series[i]["aqi"] is not None), None)
    if start is None or city.get("aqi") is None or city.get("source") not in ("cpcb", "openaq"):
        return []
    base = _day_mean(series, start)
    if not base:
        return []
    out = []
    for i in range(start, len(series)):
        mean = _day_mean(series, i)
        if series[i]["aqi"] is not None and mean is not None:
            out.append({"t": series[i]["t"], "aqi": min(500, max(0, round(city["aqi"] * (1 + DAMPING * (mean / base - 1)))))})
    return out
