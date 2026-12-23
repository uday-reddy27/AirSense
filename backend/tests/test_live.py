"""Live features: stream, history storage, insights, ask, model and alerts."""

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import accuracy, ask, history, insights, live, main, model, notify, wind
from app.cpcb import IST
from app.ratelimit import RateLimiter

NOW = datetime(2026, 12, 22, 10, 30, tzinfo=timezone.utc)


@pytest.fixture()
def storage(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("HISTORY_DB", str(tmp_path / "h.db"))
    if url := os.getenv("TEST_DATABASE_URL"):
        import psycopg

        monkeypatch.setenv("DATABASE_URL", url)
        with psycopg.connect(url) as con:
            con.execute("DROP TABLE IF EXISTS hourly, push_subs, forecast_log")


def test_history_and_replay_frames(storage):
    async def go():
        cities = [{"id": "Delhi/Delhi", "aqi": 100, "source": "cpcb"}]
        await history.record(cities, NOW.replace(hour=9))
        cities[0]["aqi"] = 120
        await history.record(cities, NOW)
        await history.record(cities, NOW)  # same hour overwrites
        return await history.get("Delhi/Delhi", now=NOW), await history.frames(24, now=NOW)

    got, frames = asyncio.run(go())
    assert [p["aqi"] for p in got["series"]] == [100, 120]
    assert frames[-1]["aqi"] == {"Delhi/Delhi": 120}
    assert insights.change_since(got["series"], 120, NOW) == 20


def test_alerts_fire_once_per_crossing(storage, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "push_enabled", lambda: True)
    monkeypatch.setattr(notify, "_send", lambda sub, payload: sent.append(json.loads(payload)) or 201)
    cities = [{"id": "Delhi/Delhi", "aqi": 250}]

    async def go():
        await notify.subscribe({"endpoint": "https://fcm.googleapis.com/x", "keys": {}}, ["Delhi/Delhi"], 200)
        await notify.send_alerts(cities)
        await notify.send_alerts(cities)
        await notify.send_alerts([{"id": "Delhi/Delhi", "aqi": 90}])
        await notify.send_alerts(cities)

    asyncio.run(go())
    assert [s["body"] for s in sent] == ["Delhi 250", "Delhi 250"]


@pytest.mark.parametrize("url,ok", [
    ("https://fcm.googleapis.com/a", True), ("https://db5.notify.windows.com/a", True),
    ("http://fcm.googleapis.com/a", False), ("https://evil.com/a", False),
    ("https://fcm.googleapis.com.evil.com/a", False), ("https://127.0.0.1/a", False),
])
def test_only_real_push_services(url, ok):
    assert notify.allowed_endpoint(url) is ok


def test_stream_sends_each_new_snapshot_once():
    stamps = iter(["a", "a", "b"])
    calls = 0

    async def gone():
        nonlocal calls
        calls += 1
        return calls > 3

    async def collect():
        return [e async for e in live.events(lambda: next(stamps), gone, poll=0)]

    out = asyncio.run(collect())
    assert [json.loads(e.split("data: ")[1])["fetched_at"] for e in out if e.startswith("event")] == ["a", "b"]


def test_ask_understands_time_and_profile():
    now = datetime(2026, 12, 22, 9, 0, tzinfo=IST)
    city = {"city": "Hyderabad", "aqi": 80, "source": "cpcb"}
    q = "Is it safe to jog in Hyderabad at 6 pm?"
    assert ask.find_city(q, [city]) is city and ask.profile_of(q) == "runner"
    assert ask.target_time(q, now).hour == 18
    out = ask.answer(q, city, [{"t": "2026-12-22T18:00", "aqi": 210}], now)
    assert "210" in out and "indoors" in out
    assert "no forecast" in ask.answer("Hyderabad tomorrow evening?", city, [], now)


def test_model_learns_a_daily_cycle_and_reports_baseline():
    points = [(h % 24, 100 + 40 * ((h % 24) > 12)) for h in range(400)]
    out = model.train(points)
    assert out["beats_baseline"] is False or out["mae"] <= out["baseline_mae"]
    assert 100 <= out["aqi"] <= 140 and model.train(points[:50]) is None


def test_confidence_flags_stuck_single_station():
    city = {"source": "cpcb", "updated": NOW.isoformat(), "aqi": 90}
    out = insights.confidence(city, [{"aqi": 90}], [{"aqi": 90}] * 6, NOW)
    assert out["level"] == "low" and len(out["reasons"]) == 2


@pytest.fixture()
def client(storage, monkeypatch):
    monkeypatch.delenv("DATA_GOV_API_KEY", raising=False)
    monkeypatch.setattr(main, "limiter", RateLimiter(10_000))
    main._view = None

    async def no_forecast(city):
        return []

    async def arrows():
        return [{"lat": 17, "lon": 78, "speed": 5, "from_deg": 90}]

    monkeypatch.setattr(live, "_forecast", no_forecast)
    monkeypatch.setattr(live, "_past", no_forecast)
    monkeypatch.setattr(wind, "current", arrows)
    with TestClient(main.app) as c:
        yield c


def test_live_endpoints(client):
    out = client.get("/api/insights", params={"state": "Delhi", "city": "Delhi", "profile": "asthma"}).json()
    assert out["confidence"]["level"] and out["advice"]["text"] and out["model"] is None
    assert "Delhi" in client.get("/api/ask", params={"q": "How is Delhi now?"}).json()["answer"]
    assert client.get("/api/replay").status_code == 200
    assert client.get("/api/wind").json()["arrows"]
    assert client.get("/api/features").json()["push"] is False


def test_push_is_off_until_configured(client):
    body = {"subscription": {"endpoint": "https://fcm.googleapis.com/a", "keys": {"p256dh": "a", "auth": "b"}}, "cities": ["Delhi/Delhi"], "threshold": 200}
    assert client.post("/api/push/subscribe", json=body).status_code == 503


def test_accuracy_compares_saved_forecasts_with_later_readings(storage, monkeypatch):
    start = datetime(2026, 12, 23, 6, 10, tzinfo=timezone.utc)
    # one point per IST hour, AQI 100 everywhere
    series = [{"t": f"2026-12-{d}T{h:02d}:00", "aqi": 100, "pm25": 1, "pm10": 1} for d in (23, 24, 25) for h in range(24)]

    async def fake(lat, lon):
        return {"model": "m", "series": series, "peak": None}

    monkeypatch.setattr(accuracy.forecast, "get_forecast", fake)
    monkeypatch.setattr(accuracy, "MIN_SAMPLES", 1)

    def city(aqi, at, **extra):
        return {"id": "Delhi/Delhi", "city": "Delhi", "aqi": aqi, "source": "cpcb", "lat": 28.6, "lon": 77.2, "updated": at.isoformat(), **extra}

    async def go():
        first = await accuracy.update([city(160, start)], start)
        again = await accuracy.update([city(160, start)], start)
        later = start + timedelta(hours=1)
        await accuracy.update([city(150, later)], later)
        return first, again, await accuracy.report()

    first, again, report = asyncio.run(go())
    one = report["leads"][0]
    assert first == 5 and again == 0
    assert one["samples"] == 1 and one["model"] == 50 and one["same_as_now"] == 10
    assert one["adjusted"] < one["model"]
    assert accuracy.fresh_station_cities([city(90, start - timedelta(hours=5))], start) == []
    assert accuracy.fresh_station_cities([city(90, start, source="modelled")], start) == []
