"""Wind falls back to a second provider, and late readings anchor the forecast."""

import asyncio

import httpx

from app import wind
from app.forecast import calibrate


def test_wind_falls_back_when_open_meteo_refuses(monkeypatch):
    async def refused(client):
        raise httpx.HTTPError("429")

    async def backup(client):
        return [{"lat": 17, "lon": 78, "speed": 9.0, "from_deg": 90}]

    monkeypatch.setattr(wind, "_cache", None)
    monkeypatch.setattr(wind, "_open_meteo", refused)
    monkeypatch.setattr(wind, "_met_norway", backup)
    assert asyncio.run(wind.current())[0]["speed"] == 9.0


def test_met_norway_speed_is_converted_to_kmh():
    body = {"properties": {"timeseries": [{"data": {"instant": {"details": {"wind_speed": 2.5, "wind_from_direction": 180}}}}]}}
    assert wind.parse_met(1, 2, body)["speed"] == 9.0 and wind.parse_met(1, 2, {}) is None


def test_late_reading_is_applied_at_the_hour_it_was_taken():
    data = {"model": "m", "peak": None, "series": [{"t": f"2026-12-23T{h:02d}:00", "aqi": 100} for h in range(24)]}
    city = {"aqi": 160, "source": "cpcb", "updated": "2026-12-23T14:00:00+05:30"}
    out = [p["aqi"] for p in calibrate(data, city, "2026-12-23T16:00")["series"]]
    assert out[13] == 100 and out[14] == 160 and 100 < out[16] < 160
