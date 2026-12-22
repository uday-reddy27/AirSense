"""Towns without a station can still be looked up, and are labelled as modelled."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main, modelled, places
from app.ratelimit import RateLimiter


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.delenv("DATA_GOV_API_KEY", raising=False)
    monkeypatch.setenv("HISTORY_DB", str(tmp_path / "h.db"))
    monkeypatch.setattr(main, "limiter", RateLimiter(10_000))
    monkeypatch.setattr(places, "_places", {})

    async def geocode(name):
        return ("Khammam", "Telangana", 17.25, 80.15) if name.lower() == "khammam" else None

    async def rows(cities):
        city, state, lat, lon = cities[0]
        return modelled.to_records(cities, {"current": {"time": "2026-12-22T10:00", "pm2_5": 40, "pm10": 80, "nitrogen_dioxide": 20, "carbon_monoxide": 400}})

    monkeypatch.setattr(places, "geocode", geocode)
    monkeypatch.setattr(modelled, "fetch_rows", rows)
    main._view = None
    with TestClient(main.app) as c:
        yield c


def test_lookup_returns_modelled_city_that_detail_endpoints_accept(client):
    city = client.get("/api/lookup", params={"q": "Khammam"}).json()
    assert city["id"] == "Telangana/Khammam" and city["source"] == "modelled" and city["aqi"] is not None
    q = {"state": "Telangana", "city": "Khammam"}
    detail = client.get("/api/city", params=q).json()
    assert detail["source"] == "modelled" and detail["stations"]
    assert client.get("/api/history", params=q).status_code == 200


def test_lookup_unknown_and_too_short(client):
    assert client.get("/api/lookup", params={"q": "Zzzzz"}).status_code == 404
    assert client.get("/api/lookup", params={"q": "ab"}).status_code == 422


def test_lookup_provider_failure_is_502(client, monkeypatch):
    async def boom(name):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(places, "geocode", boom)
    assert client.get("/api/lookup", params={"q": "Khammam"}).status_code == 502
