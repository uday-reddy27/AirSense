"""A flaky or rate-limited OpenAQ must degrade gracefully, not wipe out coverage."""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import cpcb, openaq

TARGETS = [("Delhi", "Delhi", 28.6139, 77.209), ("Pune", "Maharashtra", 18.52, 73.86)]


def _loc(i, lat, lon):
    recent = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    return {"id": i, "name": f"Stn {i}", "coordinates": {"latitude": lat, "longitude": lon}, "datetimeLast": {"utc": recent},
            "sensors": [{"id": i * 10 + n, "parameter": {"name": p, "units": "µg/m³"}} for n, p in enumerate(["pm25", "pm10", "no2"])]}


class FakeApi:
    def __init__(self):
        self.calls: list[str] = []
        self.rate_limit_after: int | None = None  # answer 429 once this many /latest calls were made

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if request.url.path == "/v3/locations":
            return httpx.Response(200, json={"results": [_loc(1, 28.61, 77.21), _loc(2, 18.52, 73.85)]})
        n = sum(1 for c in self.calls if c.endswith("/latest"))
        if self.rate_limit_after is not None and n > self.rate_limit_after:
            return httpx.Response(429)
        lid = int(request.url.path.split("/")[3])
        base = {"datetime": {"utc": "2026-12-20T09:00:00Z"}}
        return httpx.Response(200, json={"results": [{**base, "sensorsId": lid * 10 + n_, "value": v} for n_, v in enumerate((90, 160, 40))]})


@pytest.fixture()
def api(monkeypatch):
    monkeypatch.setenv("OPENAQ_API_KEY", "k")
    fake = FakeApi()
    real = httpx.AsyncClient
    monkeypatch.setattr(openaq.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(fake), **kw))
    return fake


def run(coro):
    return asyncio.run(coro)


def test_second_pass_reuses_cached_stations(api):
    assert {r["city"] for r in run(openaq.fetch_missing(TARGETS))} == {"Delhi", "Pune"}
    n = len(api.calls)
    run(openaq.fetch_missing(TARGETS))
    assert len(api.calls) == n, "no upstream calls while the cache is fresh"


def test_rate_limit_keeps_what_was_fetched_and_stale_rows_afterwards(api, monkeypatch):
    api.rate_limit_after = 1  # Delhi succeeds, Pune hits the limit
    rows = run(openaq.fetch_missing(TARGETS))
    assert {r["city"] for r in rows} == {"Delhi"}, "partial results are kept, not discarded"
    # Later the cache has expired and the API is blocked entirely: Delhi's last good rows are still served.
    monkeypatch.setattr(openaq, "_latest_cache", {})
    api.rate_limit_after = 0
    rows = run(openaq.fetch_missing(TARGETS))
    assert {r["city"] for r in rows} == {"Delhi"}


def test_stale_rows_expire(api, monkeypatch):
    run(openaq.fetch_missing(TARGETS[:1]))
    monkeypatch.setattr(openaq, "_latest_cache", {})
    monkeypatch.setattr(openaq, "STALE_TTL", -1)
    api.rate_limit_after = 0
    assert run(openaq.fetch_missing(TARGETS[:1])) == []


def test_national_average_uses_measured_cities_only():
    def rec(city, src, pm25, pm10, no2):
        return [{"state": "S", "city": city, "station": city, "last_update": "20-12-2026 10:00:00", "latitude": "20", "longitude": "78",
                 "pollutant_id": p, "avg_value": str(v), "_src": src} for p, v in (("PM2.5", pm25), ("PM10", pm10), ("NO2", no2))]

    rows = rec("Measured", "cpcb", 30, 60, 20) + rec("Estimated", "modelled", 250, 400, 90)
    snap = cpcb.build_snapshot(rows)
    by = {c["city"]: c for c in snap["cities"]}
    assert snap["national"]["aqi"] == by["Measured"]["aqi"] and snap["national"]["basis"] == "measured"
    only_model = cpcb.build_snapshot(rec("Estimated", "modelled", 250, 400, 90))
    assert only_model["national"]["basis"] == "modelled" and only_model["national"]["aqi"] is not None
