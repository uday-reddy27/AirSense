"""The JSON the API sends must match the published schemas (what the frontend relies on)."""

import pytest
from fastapi.testclient import TestClient

from app import main, schemas as S
from app.ratelimit import RateLimiter


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.delenv("DATA_GOV_API_KEY", raising=False)  # sample data, no network
    monkeypatch.setenv("HISTORY_DB", str(tmp_path / "h.db"))
    monkeypatch.setattr(main, "limiter", RateLimiter(10_000))
    main._view = None
    with TestClient(main.app) as c:
        yield c


def first_city(client):
    return client.get("/api/snapshot").json()["cities"][0]


def test_snapshot_matches_schema_and_supports_etag(client):
    r = client.get("/api/snapshot")
    snap = S.Snapshot.model_validate(r.json())
    assert snap.cities and snap.national.cities == len(snap.cities)
    assert client.get("/api/snapshot", headers={"If-None-Match": r.headers["etag"]}).status_code == 304
    assert r.headers["x-request-id"] and "app;dur=" in r.headers["server-timing"]


def test_city_history_and_health_match_schema(client):
    c = first_city(client)
    q = {"state": c["state"], "city": c["city"]}
    detail = S.CityDetail.model_validate(client.get("/api/city", params=q).json())
    assert detail.city.id == c["id"] and detail.stations
    S.History.model_validate(client.get("/api/history", params=q).json())
    h = S.Health.model_validate(client.get("/api/health").json())
    assert h.version == main.VERSION


def test_unknown_city_is_404_with_detail(client):
    r = client.get("/api/city", params={"state": "Nope", "city": "Nowhere"})
    assert r.status_code == 404 and S.ErrorBody.model_validate(r.json())


def test_nearest_returns_closest_city_and_validates_input(client):
    c = first_city(client)
    r = client.get("/api/nearest", params={"lat": c["lat"] + 0.01, "lon": c["lon"]})
    near = S.Nearest.model_validate(r.json())
    assert near.city.id == c["id"] or near.distance_km < 25
    assert client.get("/api/nearest", params={"lat": 120, "lon": 0}).status_code == 422
    assert client.get("/api/nearest", params={"lat": -50, "lon": 0}).status_code == 404  # middle of the ocean
