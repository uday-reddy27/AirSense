"""Early warnings, their scoring, and one-time safe alerts."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

from app import forecast, notify, smart_alerts as sa

from test_live import storage  # noqa: F401  (fixture: SQLite, or Postgres if configured)

NOW = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)  # 11:30 IST
SUB = {"endpoint": "https://fcm.googleapis.com/x", "keys": {}}


def setup(monkeypatch, sent):
    series = [{"t": f"2026-12-23T{h:02d}:00", "aqi": 100 if h < 15 else 260} for h in range(24)]

    async def fake(lat, lon):
        return {"model": "m", "series": series, "peak": None}

    monkeypatch.setattr(forecast, "get_forecast", fake)
    monkeypatch.setattr(notify, "push_enabled", lambda: True)
    monkeypatch.setattr(notify, "_send", lambda sub, payload: sent.append(json.loads(payload)) or 201)


def city(aqi):
    return {"id": "Delhi/Delhi", "city": "Delhi", "aqi": aqi, "source": "cpcb", "lat": 28.6, "lon": 77.2}


def test_warns_once_before_the_crossing_and_scores_it(storage, monkeypatch):  # noqa: F811
    sent: list = []
    setup(monkeypatch, sent)

    async def go():
        await notify.subscribe(SUB, ["Delhi/Delhi"], 200)
        await sa.run([city(100)], NOW)
        await sa.run([city(100)], NOW + timedelta(hours=1))  # no repeat
        await sa.run([city(230)], NOW + timedelta(hours=4))  # it came true
        return await sa.report()

    report = asyncio.run(go())
    assert len(sent) == 1 and "3 PM" in sent[0]["body"]
    assert report == {"checked": 1, "came_true": 1}


def test_missed_warning_is_counted(storage, monkeypatch):  # noqa: F811
    setup(monkeypatch, [])

    async def go():
        await notify.subscribe(SUB, ["Delhi/Delhi"], 200)
        await sa.run([city(100)], NOW)
        await sa.run([city(100)], NOW + timedelta(hours=9))
        return await sa.report()

    assert asyncio.run(go())["came_true"] == 0


def test_safe_alert_fires_once_when_air_clears(storage, monkeypatch):  # noqa: F811
    sent: list = []
    setup(monkeypatch, sent)

    async def go():
        await sa.watch_safe(SUB, "Delhi/Delhi", 100, NOW)
        for aqi in (180, 90, 80):
            await sa.run([city(aqi)], NOW)

    asyncio.run(go())
    assert [s["title"] for s in sent] == ["Delhi is clear now"]


def test_test_push_reports_status_and_is_throttled(monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "_send", lambda sub, payload: calls.append(payload) or 403)
    notify._tested.clear()

    async def go():
        sub = {"endpoint": "https://fcm.googleapis.com/x", "keys": {}}
        assert await notify.send_test(sub) == 403
        assert await notify.send_test(sub) is None

    asyncio.run(go())
    assert len(calls) == 1


def test_quiet_hours_hold_alerts_and_status_lists_them(storage, monkeypatch):  # noqa: F811
    sent = []
    setup(monkeypatch, sent)
    assert notify.in_quiet(22, 7, 23) and notify.in_quiet(22, 7, 6)
    assert not notify.in_quiet(22, 7, 7) and not notify.in_quiet(9, 17, 8)

    async def go():
        await sa.watch_safe(SUB, "Delhi/Delhi", 100, NOW)
        await notify.set_quiet(SUB["endpoint"], 11, 12)  # NOW is 11:30 IST
        assert await sa.send_safe({"Delhi/Delhi": city(80)}, NOW) == 0
        status = await notify.status(SUB["endpoint"])
        assert status["safe"] == [{"city": "Delhi/Delhi", "max_aqi": 100}]
        assert status["quiet"] == {"start": 11, "end": 12}
        assert await sa.send_safe({"Delhi/Delhi": city(80)}, NOW + timedelta(hours=1)) == 1
        await notify.set_quiet(SUB["endpoint"], None, None)
        assert (await notify.status(SUB["endpoint"]))["quiet"] is None

    asyncio.run(go())
