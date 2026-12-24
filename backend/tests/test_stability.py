"""Rate limiting by real address, data age and browser error reports."""

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app import main
from app.cpcb import IST


def test_forged_forwarded_header_does_not_dodge_the_limit(monkeypatch):
    monkeypatch.setattr(main, "limiter", main.RateLimiter(2))
    monkeypatch.setattr(main, "RATE_LIMIT", 2)
    client = TestClient(main.app)
    codes = [client.post("/api/client-error", json={"message": "x"}, headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code for i in range(3)]
    assert codes == [204, 204, 429]
    other = client.post("/api/client-error", json={"message": "x"}, headers={"CF-Connecting-IP": "203.0.113.9"})
    assert other.status_code == 204


def test_client_error_is_size_limited(monkeypatch):
    monkeypatch.setattr(main, "limiter", main.RateLimiter(100))
    assert TestClient(main.app).post("/api/client-error", json={"message": "x" * 301}).status_code == 422


def test_reading_age_uses_newest_cpcb_city():
    now = datetime(2026, 12, 24, 12, 0, tzinfo=IST)
    city = lambda hours, source="cpcb": {"source": source, "updated": (now - timedelta(hours=hours)).isoformat()}
    assert main.reading_age({"cities": [city(5), city(2), city(0, "openaq")]}, now) == 7200
    assert main.reading_age({"cities": [city(1, "modelled")]}, now) is None
    assert main.reading_age(None, now) is None


def test_station_list_has_only_located_measured_stations(monkeypatch):
    base = {"state": "Delhi", "city": "Delhi", "lat": 28.6, "lon": 77.2, "aqi": 120, "updated": None, "readings": {}}
    stations = [{**base, "name": "a", "source": "cpcb"}, {**base, "name": "b", "source": "modelled"}, {**base, "name": "c", "source": "cpcb", "lat": None}]

    async def fake():
        return type("V", (), {"etag": 'W/"1"', "snap": {"stations": stations}})()

    monkeypatch.setattr(main, "view", fake)
    client = TestClient(main.app)
    assert [s["name"] for s in client.get("/api/stations").json()["stations"]] == ["a"]
    assert client.get("/api/stations", headers={"If-None-Match": 'W/"1"'}).status_code == 304
