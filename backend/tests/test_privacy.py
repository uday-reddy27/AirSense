"""The privacy policy promises that one button removes a device's data."""

import asyncio
import logging

from app import cpcb, db, notify, smart_alerts
from app.security import HideQuery

from test_live import storage  # noqa: F401  (fixture)

SUB = {"endpoint": "https://fcm.googleapis.com/mine", "keys": {"p256dh": "a", "auth": "b"}}
OTHER = {"endpoint": "https://fcm.googleapis.com/other", "keys": {"p256dh": "a", "auth": "b"}}
TABLES = ("push_subs", "safe_watch", "warnings", "quiet")


def test_forget_removes_only_this_device(storage):  # noqa: F811
    async def go():
        for sub in (SUB, OTHER):
            await notify.subscribe(sub, ["Delhi/Delhi"], 200)
            await smart_alerts.watch_safe(sub, "Delhi/Delhi", 100)
            await notify.set_quiet(sub["endpoint"], 22, 7)
            row = (sub["endpoint"], "Delhi/Delhi", "2027-01-01T00:00:00Z", "2027-01-01T08:00:00Z", 200)
            await db.run(lambda cur: cur.run("INSERT INTO warnings (endpoint, city_id, made, deadline, threshold) VALUES (?,?,?,?,?)", row))
        await notify.forget(SUB["endpoint"])
        return {t: await db.run(lambda cur: [r[0] for r in cur.all(f"SELECT endpoint FROM {t}")]) for t in TABLES}

    left = asyncio.run(go())
    assert left == {t: [OTHER["endpoint"]] for t in TABLES}


def test_turning_alerts_off_also_removes_quiet_hours(storage):  # noqa: F811
    async def go():
        await notify.subscribe(SUB, ["Delhi/Delhi"], 200)
        await notify.set_quiet(SUB["endpoint"], 22, 7)
        await notify.unsubscribe(SUB["endpoint"])
        alone = (await notify.status(SUB["endpoint"]))["quiet"]
        await smart_alerts.watch_safe(SUB, "Delhi/Delhi", 100)
        await notify.set_quiet(SUB["endpoint"], 22, 7)
        await notify.unsubscribe(SUB["endpoint"])
        return alone, (await notify.status(SUB["endpoint"]))["quiet"]

    assert asyncio.run(go()) == (None, {"start": 22, "end": 7})


def test_access_log_drops_query_strings():
    args = ("1.2.3.4:5", "GET", "/api/nearest?lat=17.38&lon=78.48", "1.1", 200)
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', args, None)
    assert HideQuery().filter(record)
    assert "/api/nearest HTTP" in record.getMessage() and "17.38" not in record.getMessage()


def test_public_error_text_hides_api_keys():
    assert "SECRET123" not in cpcb.describe(ValueError("bad url https://x/y?api-key=SECRET123&a=1"))
