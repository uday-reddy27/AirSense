import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app import cpcb, forecast, main
from app.cache import SwrCache
from app.sample import sample_records


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.delenv("DATA_GOV_API_KEY", raising=False)
    main.snapshot_cache = SwrCache(cpcb.load_snapshot, ttl=600, stale_ttl=3600)
    with TestClient(main.app) as c:
        yield c


def test_build_snapshot_groups_and_scores():
    rows = [
        {"state": "S", "city": "C", "station": "A", "last_update": "01-01-2026 10:00:00", "pollutant_id": "PM2.5", "pollutant_avg": "80"},
        {"state": "S", "city": "C", "station": "A", "last_update": "01-01-2026 10:00:00", "pollutant_id": "PM10", "pollutant_avg": "120"},
        {"state": "S", "city": "C", "station": "A", "last_update": "01-01-2026 10:00:00", "pollutant_id": "NO2", "pollutant_avg": "NA"},
        {"state": "S", "city": "C", "station": "A", "last_update": "01-01-2026 10:00:00", "pollutant_id": "SO2", "pollutant_avg": "10"},
        {"state": "S", "city": "C", "station": "B", "last_update": "01-01-2026 10:00:00", "pollutant_id": "PM2.5", "pollutant_avg": "10"},
    ]
    snap = cpcb.build_snapshot(rows)
    assert len(snap["stations"]) == 2 and len(snap["cities"]) == 1
    scored = [s for s in snap["stations"] if s["aqi"] is not None]
    assert len(scored) == 1 and scored[0]["name"] == "A"  # B has too few pollutants
    assert snap["cities"][0]["aqi"] == scored[0]["aqi"]
    assert snap["cities"][0]["updated"].endswith("+05:30")


def test_parse_helpers():
    assert cpcb.parse_value("NA") is None and cpcb.parse_value("-3") is None and cpcb.parse_value("12.5") == 12.5
    assert cpcb.parse_time("11-07-2022 05:00:00").hour == 5
    assert cpcb.parse_time("garbage") is None


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_snapshot_sample_mode_and_etag(client):
    r = client.get("/api/snapshot")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "sample" and body["cities"]
    assert "stations" not in body
    again = client.get("/api/snapshot", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304


def test_city_and_404(client):
    ok = client.get("/api/city", params={"state": "Delhi", "city": "Delhi"})
    assert ok.status_code == 200 and ok.json()["stations"]
    assert client.get("/api/city", params={"state": "x", "city": "y"}).status_code == 404


def test_forecast_uses_provider_and_maps_to_aqi(client, monkeypatch):
    forecast._store.clear()
    hours = 6
    payload = {
        "hourly": {
            "time": [f"2026-01-01T0{i}:00" for i in range(hours)],
            "pm2_5": [20, 40, 70, 100, 130, 200],
            "pm10": [40, 80, 120, 180, 220, 300],
            "nitrogen_dioxide": [10, 20, 30, 40, 50, 60],
            "sulphur_dioxide": [5] * hours,
            "carbon_monoxide": [400] * hours,
            "ozone": [30] * hours,
        }
    }

    class FakeClient:
        def __init__(self, *a, **k): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *a): ...
        async def get(self, url, params=None):
            return httpx.Response(200, json=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(forecast.httpx, "AsyncClient", FakeClient)
    r = client.get("/api/forecast", params={"state": "Delhi", "city": "Delhi"})
    assert r.status_code == 200
    series = r.json()["series"]
    assert len(series) == hours
    aqis = [p["aqi"] for p in series]
    assert aqis == sorted(aqis) and aqis[0] < aqis[-1]
    assert r.json()["peak"]["aqi"] == aqis[-1]


def test_forecast_provider_failure_is_502(client, monkeypatch):
    forecast._store.clear()

    async def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(forecast, "get_forecast", boom)
    assert client.get("/api/forecast", params={"state": "Delhi", "city": "Delhi"}).status_code == 502


def test_cache_serves_stale_and_coalesces():
    calls = 0

    async def loader():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        return calls

    async def run():
        cache = SwrCache(loader, ttl=0.05, stale_ttl=5)
        first = await asyncio.gather(*(cache.get() for _ in range(10)))
        assert set(first) == {1} and calls == 1  # coalesced into one fetch
        await asyncio.sleep(0.08)
        assert await cache.get() == 1  # stale value served immediately
        await asyncio.sleep(0.05)
        assert await cache.get() == 2  # background refresh landed

    asyncio.run(run())


def test_feed_failure_with_no_data_is_503(monkeypatch):
    async def fail():
        raise httpx.ConnectError("no network")

    main.snapshot_cache = SwrCache(fail, ttl=600, stale_ttl=3600)
    with TestClient(main.app) as c:
        assert c.get("/api/snapshot").status_code == 503


def test_sample_records_shape():
    rows = sample_records()
    assert rows and {"state", "city", "station", "pollutant_id", "avg_value", "last_update"} <= rows[0].keys()


# ---- live CPCB path (HTTP mocked: the real feed needs a personal API key) ----

def _cpcb_rows(n, state="Delhi", city="Delhi"):
    return [
        {"state": state, "city": city, "station": f"S{i}", "last_update": "18-12-2026 10:00:00",
         "pollutant_id": pid, "avg_value": val, "latitude": "28.6", "longitude": "77.2"}
        for i in range(n) for pid, val in (("PM2.5", "90"), ("PM10", "150"), ("NO2", "50"), ("CO", "1.2"))
    ]


def test_fetch_records_paginates_until_short_page(monkeypatch):
    pages = {0: _cpcb_rows(250)[:1000], 1000: _cpcb_rows(5)}  # first page is "full" (1000), second short
    full = _cpcb_rows(250)  # 1000 rows
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["api-key"] == "k" and request.url.params["format"] == "json"
        offset = int(request.url.params["offset"])
        seen.append(offset)
        return httpx.Response(200, json={"records": full if offset == 0 else _cpcb_rows(5)})

    real = httpx.AsyncClient
    monkeypatch.setattr(cpcb.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    rows = asyncio.run(cpcb.fetch_records("k"))
    assert seen == [0, 1000] and len(rows) == 1000 + 20


def test_load_snapshot_live_uses_feed_coordinates(monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "k")

    async def fake_fetch(key):
        assert key == "k"
        return _cpcb_rows(3)

    async def no_geo(cities):  # must not hit the network when coordinates come from the feed
        return None

    monkeypatch.setattr(cpcb, "fetch_records", fake_fetch)
    monkeypatch.setattr(cpcb.geo, "resolve_many", no_geo)
    snap = asyncio.run(cpcb.load_snapshot())
    assert snap["source"] == "cpcb"
    city = snap["cities"][0]
    assert city["station_count"] == 3 and city["aqi"] is not None
    assert round(city["lat"], 1) == 28.6


def test_load_snapshot_empty_feed_raises(monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "k")

    async def empty(key):
        return []

    async def no_fallback(reason):
        raise RuntimeError("fallback down")

    monkeypatch.setattr(cpcb, "fetch_records", empty)
    monkeypatch.setattr("app.modelled.fetch_modelled", no_fallback)
    with pytest.raises(RuntimeError):
        asyncio.run(cpcb.load_snapshot())


def test_bad_key_is_503_not_500(monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "bad")

    async def unauthorized(key):
        raise httpx.HTTPStatusError("403", request=httpx.Request("GET", "http://x"), response=httpx.Response(403))

    async def no_fallback(reason):
        raise httpx.ConnectError("fallback down")

    monkeypatch.setattr(cpcb, "fetch_records", unauthorized)
    monkeypatch.setattr("app.modelled.fetch_modelled", no_fallback)
    main.snapshot_cache = SwrCache(cpcb.load_snapshot, ttl=600, stale_ttl=3600)
    with TestClient(main.app) as c:
        r = c.get("/api/snapshot")
        assert r.status_code == 503 and "unavailable" in r.json()["detail"]


# ---- feed robustness ---------------------------------------------------------

def _patch_transport(monkeypatch, handler):
    real = httpx.AsyncClient
    monkeypatch.setattr(cpcb.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    async def no_sleep(_): ...
    monkeypatch.setattr(cpcb.asyncio, "sleep", no_sleep)


def test_fetch_concurrent_pages_when_total_known(monkeypatch):
    seen = []

    def handler(request):
        off = int(request.url.params["offset"]); seen.append(off)
        n = 1000 if off < 2000 else 40
        return httpx.Response(200, json={"total": 2040, "records": _cpcb_rows(250)[:n] if n == 1000 else _cpcb_rows(10)})

    _patch_transport(monkeypatch, handler)
    rows = asyncio.run(cpcb.fetch_records("k"))
    assert sorted(seen) == [0, 1000, 2000] and len(rows) == 2040


def test_fetch_retries_then_succeeds(monkeypatch):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] < 3:
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"records": _cpcb_rows(2)})

    _patch_transport(monkeypatch, handler)
    assert len(asyncio.run(cpcb.fetch_records("k"))) == 8 and calls["n"] == 3


def test_fetch_keeps_partial_data_when_later_page_fails(monkeypatch):
    def handler(request):
        if int(request.url.params["offset"]) == 1000:
            return httpx.Response(500)
        return httpx.Response(200, json={"total": 2000, "records": _cpcb_rows(250)})

    _patch_transport(monkeypatch, handler)
    assert len(asyncio.run(cpcb.fetch_records("k"))) == 1000


def test_fetch_bad_key_fails_fast(monkeypatch):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(403)

    _patch_transport(monkeypatch, handler)
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(cpcb.fetch_records("k"))
    assert calls["n"] == 1


def test_cache_backs_off_after_failure():
    calls = {"n": 0}

    async def loader():
        calls["n"] += 1
        raise httpx.ConnectError("down")

    async def run():
        cache = SwrCache(loader, ttl=60, stale_ttl=600)
        for _ in range(3):
            with pytest.raises(httpx.ConnectError):
                await cache.get()
        assert calls["n"] == 1  # later visitors did not re-hit the failing upstream

    asyncio.run(run())


# ---- first load must not hang visitors ---------------------------------------

def test_slow_first_load_returns_503_fast_then_succeeds(monkeypatch):
    gate = asyncio.Event()

    async def slow_loader():
        await gate.wait()
        return cpcb.build_snapshot(sample_records(), source="sample")

    monkeypatch.setattr(main, "FIRST_LOAD_WAIT", 0.1)
    main.snapshot_cache = SwrCache(slow_loader, ttl=600, stale_ttl=3600)

    async def run():
        with pytest.raises(main.HTTPException) as e:
            await main.current()
        assert e.value.status_code == 503 and e.value.headers["Retry-After"] == "5"
        gate.set()  # the shielded fetch kept running in the background
        snap = await main.current()
        assert snap["cities"]

    asyncio.run(run())


def test_health_reports_last_error(monkeypatch):
    async def fail():
        raise httpx.ReadTimeout("slow")

    main.snapshot_cache = SwrCache(fail, ttl=600, stale_ttl=3600)
    with TestClient(main.app) as c:
        c.get("/api/snapshot")
        assert "ReadTimeout" in c.get("/api/health").json()["last_error"]


# ---- CPCB unreachable -> modelled fallback ------------------------------------

def _meteo_payload(n):
    cur = {"time": "2026-12-19T20:00", "pm2_5": 95.0, "pm10": 160.0, "nitrogen_dioxide": 40.0,
           "sulphur_dioxide": 12.0, "carbon_monoxide": 900.0, "ozone": 45.0}
    return [{"current": dict(cur)} for _ in range(n)]


def _mock_meteo(monkeypatch, status=200):
    from app import modelled

    def handler(request):
        n = len(request.url.params["latitude"].split(","))
        return httpx.Response(status, json=_meteo_payload(n))

    real = httpx.AsyncClient
    monkeypatch.setattr(modelled.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def test_fallback_to_modelled_when_cpcb_times_out(monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "k")
    monkeypatch.setattr(cpcb, "CPCB_DEADLINE", 0.05)

    async def hang(key):
        await asyncio.sleep(5)

    monkeypatch.setattr(cpcb, "fetch_records", hang)
    _mock_meteo(monkeypatch)
    snap = asyncio.run(cpcb.load_snapshot())
    assert snap["source"] == "modelled" and "no complete response" in snap["notice"]
    from app.modelled import CITIES
    assert len(snap["cities"]) == len(CITIES)
    c = next(x for x in snap["cities"] if x["city"] == "Delhi")
    assert c["aqi"] is not None and c["lat"] == 28.6139 and c["pollutants"]["CO"] == 0.9


def test_fallback_reports_rejected_key(monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "bad")

    async def forbidden(key):
        raise httpx.HTTPStatusError("403", request=httpx.Request("GET", "http://x"), response=httpx.Response(403))

    monkeypatch.setattr(cpcb, "fetch_records", forbidden)
    _mock_meteo(monkeypatch)
    snap = asyncio.run(cpcb.load_snapshot())
    assert snap["source"] == "modelled" and "API key rejected" in snap["notice"]


def test_modelled_api_serves_notice_and_health_source(monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "k")

    async def boom(key):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(cpcb, "fetch_records", boom)
    _mock_meteo(monkeypatch)
    main.snapshot_cache = SwrCache(cpcb.load_snapshot, ttl=600, stale_ttl=3600)
    with TestClient(main.app) as c:
        body = c.get("/api/snapshot").json()
        assert body["source"] == "modelled" and "ReadTimeout" in body["notice"]
        h = c.get("/api/health").json()
        assert h["source"] == "modelled" and h["live"] is True
        assert c.get("/api/city", params={"state": "Delhi", "city": "Delhi"}).json()["stations"]


def test_state_underscores_are_normalised():
    rows = [{"state": "Andhra_Pradesh", "city": "X", "station": "S", "last_update": "01-01-2026 10:00:00",
             "pollutant_id": p, "pollutant_avg": "50"} for p in ("PM2.5", "PM10", "NO2")]
    assert cpcb.build_snapshot(rows)["cities"][0]["state"] == "Andhra Pradesh"


# ---- probe diagnostics --------------------------------------------------------

def test_notice_includes_probe_result(monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "k")

    async def boom(key):
        raise httpx.ReadTimeout("slow")

    async def probe_fail(key):
        return "test request failed after 15s: ConnectTimeout"

    monkeypatch.setattr(cpcb, "fetch_records", boom)
    monkeypatch.setattr(cpcb, "probe", probe_fail)
    _mock_meteo(monkeypatch)
    snap = asyncio.run(cpcb.load_snapshot())
    assert "ReadTimeout" in snap["notice"] and "test request failed after 15s: ConnectTimeout" in snap["notice"]


def test_probe_reports_latency_and_total(monkeypatch, real_probe):
    calls = []

    def handler(request):
        calls.append(dict(request.url.params))
        return httpx.Response(200, json={"total": 3123, "records": []})

    real = httpx.AsyncClient
    monkeypatch.setattr(cpcb.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    out = asyncio.run(real_probe("k"))
    assert "answered" in out and "3123" in out and calls[0]["limit"] == "1"


def test_probe_reports_rejected_key(monkeypatch, real_probe):
    real = httpx.AsyncClient
    monkeypatch.setattr(cpcb.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(403)), **kw))
    assert "API key rejected" in asyncio.run(real_probe("bad"))


# ---- real data.gov.in schema (record copied from a live response) --------------

REAL_ROWS = [
    {"country": "India", "state": "Andhra Pradesh", "city": "Anantapur", "station": "Gulzarpet, Anantapur - APPCB",
     "last_update": "20-12-2026 10:00:00", "latitude": "14.675886", "longitude": "77.593027",
     "pollutant_id": pid, "min_value": lo, "max_value": hi, "avg_value": avg}
    for pid, lo, hi, avg in (("PM2.5", "67", "93", "80"), ("PM10", "71", "95", "83"), ("NO2", "18", "33", "25"),
                             ("SO2", "14", "23", "17"), ("OZONE", "11", "35", "18"))
]


def test_real_schema_avg_value_is_read():
    snap = cpcb.build_snapshot(REAL_ROWS)
    st = snap["stations"][0]
    assert st["readings"] == {"PM2.5": 80.0, "PM10": 83.0, "NO₂": 25.0, "SO₂": 17.0, "O₃": 18.0}
    assert st["aqi"] == 167 and st["dominant"] == "PM2.5" and st["label"] == "Moderate"
    assert st["lat"] == 14.675886 and snap["cities"][0]["city"] == "Anantapur"


def test_live_path_skips_geocoding_when_feed_has_coordinates(monkeypatch):
    monkeypatch.setenv("DATA_GOV_API_KEY", "k")
    asked = []

    async def fake_fetch(key):
        return REAL_ROWS

    async def fake_geo(cities):
        asked.append(list(cities))

    monkeypatch.setattr(cpcb, "fetch_records", fake_fetch)
    monkeypatch.setattr(cpcb.geo, "resolve_many", fake_geo)
    snap = asyncio.run(cpcb.load_snapshot())
    assert snap["source"] == "cpcb" and asked == [[]]  # nothing needed geocoding


def test_requests_identify_with_a_browser_style_user_agent(monkeypatch, real_probe):
    seen = []

    def handler(request):
        seen.append(request.headers["user-agent"])
        return httpx.Response(200, json={"total": 1, "records": []})

    real = httpx.AsyncClient
    monkeypatch.setattr(cpcb.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    asyncio.run(cpcb.fetch_records("k"))
    asyncio.run(real_probe("k"))
    assert len(seen) == 2 and all(ua.startswith("Mozilla/5.0") and "AirSense" in ua for ua in seen)


# ---- implausible readings and hybrid coverage ----------------------------------

def test_implausible_co_is_ignored_not_scored():
    rows = [dict(r) for r in REAL_ROWS] + [dict(REAL_ROWS[0], pollutant_id="CO", min_value="30", max_value="50", avg_value="44")]
    snap = cpcb.build_snapshot(rows)
    st = snap["stations"][0]
    assert "CO" not in st["readings"] and st["aqi"] == 167 and st["dominant"] == "PM2.5"
    assert snap["ignored_readings"] == 1
    # a believable CO value is still used
    ok = cpcb.build_snapshot([dict(REAL_ROWS[0], pollutant_id="CO", avg_value="1.4")] + REAL_ROWS)
    assert ok["stations"][0]["readings"]["CO"] == 1.4 and ok["ignored_readings"] == 0


def test_hybrid_fills_missing_cities_with_modelled(monkeypatch, real_fetch_missing):
    from app import modelled

    monkeypatch.setenv("DATA_GOV_API_KEY", "k")
    asked = []

    def handler(request):
        lats = request.url.params["latitude"].split(",")
        asked.extend(lats)
        return httpx.Response(200, json=_meteo_payload(len(lats)))

    async def fake_fetch(key):
        return _cpcb_rows(3) + REAL_ROWS  # Delhi (3 stations) + Anantapur

    real = httpx.AsyncClient
    monkeypatch.setattr(modelled.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(cpcb, "fetch_records", fake_fetch)
    monkeypatch.setattr(modelled, "fetch_missing", real_fetch_missing)
    snap = asyncio.run(cpcb.load_snapshot())
    by = {c["city"]: c for c in snap["cities"]}
    assert snap["source"] == "cpcb"
    assert by["Delhi"]["source"] == "cpcb" and by["Anantapur"]["source"] == "cpcb"
    assert by["Mumbai"]["source"] == "modelled" and by["Mumbai"]["aqi"] is not None
    assert "28.6139" not in asked and "19.076" in asked  # Delhi is measured, so not requested from the model
    assert snap["national"]["measured_cities"] == 2 and snap["national"]["stations"] == 4
    assert snap["national"]["cities"] == len(snap["cities"]) > 50


def test_gap_fill_failure_keeps_live_data(monkeypatch):
    from app import modelled

    monkeypatch.setenv("DATA_GOV_API_KEY", "k")

    async def fake_fetch(key):
        return REAL_ROWS

    async def broken(exclude):
        raise httpx.ConnectError("open-meteo down")

    monkeypatch.setattr(cpcb, "fetch_records", fake_fetch)
    monkeypatch.setattr(modelled, "fetch_missing", broken)
    snap = asyncio.run(cpcb.load_snapshot())
    assert snap["source"] == "cpcb" and [c["city"] for c in snap["cities"]] == ["Anantapur"]
