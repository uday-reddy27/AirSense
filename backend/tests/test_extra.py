"""History, rate limiting, OpenAQ mapping, and API wiring."""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app import cpcb, history, main, modelled, openaq
from app.ratelimit import RateLimiter

NOW = datetime(2026, 12, 20, 10, 30, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def mem_db(monkeypatch, tmp_path):
    monkeypatch.setenv("HISTORY_DB", str(tmp_path / "h.sqlite3"))


def test_history_roundtrip_overwrites_same_hour_and_skips_sample():
    cities = [{"id": "A/B", "aqi": 100, "source": "cpcb"}, {"id": "S/S", "aqi": 50, "source": "sample"}, {"id": "N/N", "aqi": None, "source": "cpcb"}]
    assert asyncio.run(history.record(cities, NOW)) == 1
    cities[0]["aqi"] = 120
    asyncio.run(history.record(cities, NOW + timedelta(minutes=20)))
    out = asyncio.run(history.get("A/B", 24, NOW + timedelta(minutes=20)))
    assert out["series"] == [{"t": "2026-12-20T10:00:00Z", "aqi": 120}]
    assert asyncio.run(history.get("S/S", 24, NOW))["series"] == []


def test_week_over_week_summary():
    series = [{"t": (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:00:00Z"), "aqi": 200} for h in range(1, 25)]
    series += [{"t": (NOW - timedelta(hours=h)).strftime("%Y-%m-%dT%H:00:00Z"), "aqi": 150} for h in range(169, 193)]
    s = history.summarise(series, NOW)
    assert s == {"last_24h": 200, "week_ago_24h": 150, "change": 50}
    assert history.summarise(series[:3], NOW)["change"] is None  # too little data -> no claim


def test_rate_limiter_blocks_then_recovers():
    rl = RateLimiter(2, window=10)
    assert rl.allow("ip", 0)[0] and rl.allow("ip", 1)[0]
    ok, wait = rl.allow("ip", 2)
    assert not ok and wait >= 1
    assert rl.allow("other", 2)[0]
    assert rl.allow("ip", 11)[0]


def test_api_rate_limit_returns_429_but_health_is_exempt(monkeypatch):
    monkeypatch.setattr(main, "RATE_LIMIT", 2)
    monkeypatch.setattr(main, "limiter", RateLimiter(2))
    with TestClient(main.app) as c:
        codes = [c.get("/api/snapshot").status_code for _ in range(4)]
        assert 429 in codes and "Retry-After" in c.get("/api/snapshot").headers
        assert c.get("/api/health").status_code == 200


def test_openaq_disabled_without_key(monkeypatch):
    monkeypatch.delenv("OPENAQ_API_KEY", raising=False)
    assert asyncio.run(openaq.fetch_missing([("Delhi", "Delhi", 28.6, 77.2)])) == []


def _oaq_handler(request: httpx.Request) -> httpx.Response:
    assert request.headers["x-api-key"] == "k"
    if request.url.path == "/v3/locations":
        loc = lambda i, lat, lon, last: {"id": i, "name": f"Stn {i}", "coordinates": {"latitude": lat, "longitude": lon}, "datetimeLast": {"utc": last},
                                         "sensors": [{"id": i * 10 + n, "parameter": {"name": p, "units": u}} for n, (p, u) in enumerate([("pm25", "µg/m³"), ("pm10", "µg/m³"), ("no2", "µg/m³"), ("co", "µg/m³")])]}
        recent = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        return httpx.Response(200, json={"results": [loc(1, 28.61, 77.21, recent), loc(2, 19.0, 72.0, recent), loc(3, 28.62, 77.2, "2020-01-01T00:00:00Z")]})
    if request.url.path == "/v3/locations/1/latest":
        base = {"datetime": {"utc": "2026-12-20T09:00:00Z"}}
        return httpx.Response(200, json={"results": [{**base, "sensorsId": 10, "value": 180}, {**base, "sensorsId": 11, "value": 260}, {**base, "sensorsId": 12, "value": 60}, {**base, "sensorsId": 13, "value": 2400}]})
    return httpx.Response(404)


def test_openaq_fills_nearby_city_with_fresh_stations_only(monkeypatch):
    monkeypatch.setenv("OPENAQ_API_KEY", "k")
    monkeypatch.setattr(openaq, "_locations", None)
    real = httpx.AsyncClient
    monkeypatch.setattr(openaq.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(_oaq_handler), **kw))
    rows = asyncio.run(openaq.fetch_missing([("Delhi", "Delhi", 28.6139, 77.209)]))
    assert {r["station"] for r in rows} == {"Stn 1"}  # stale station 3 and far station 2 ignored
    co = next(r for r in rows if r["pollutant_id"] == "CO")
    assert float(co["avg_value"]) == pytest.approx(2.4)  # µg -> mg
    snap = cpcb.build_snapshot(rows)
    delhi = snap["cities"][0]
    assert delhi["source"] == "openaq" and delhi["aqi"] is not None
    assert snap["national"]["measured_cities"] == 1


def test_parse_time_accepts_openaq_iso_utc_and_keeps_ist_feed_format():
    assert cpcb.parse_time("2026-12-20T09:00:00Z") == datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
    assert cpcb.parse_time("20-12-2026 10:00:00").utcoffset() == timedelta(hours=5, minutes=30)
    assert cpcb.parse_time("garbage") is None and cpcb.parse_time(None) is None


def test_openaq_city_gets_an_update_time():
    rows = openaq.to_records("Telangana", "Hyderabad", {"id": 9, "name": "S", "coordinates": {"latitude": 17.4, "longitude": 78.5},
                             "sensors": [{"id": 1, "parameter": {"name": "pm25", "units": "µg/m³"}}, {"id": 2, "parameter": {"name": "pm10", "units": "µg/m³"}}, {"id": 3, "parameter": {"name": "no2", "units": "µg/m³"}}]},
                             [{"sensorsId": i, "value": v, "datetime": {"utc": "2026-12-20T09:00:00Z"}} for i, v in ((1, 30), (2, 70), (3, 20))])
    city = cpcb.build_snapshot(rows)["cities"][0]
    assert city["updated"] is not None and city["source"] == "openaq"
