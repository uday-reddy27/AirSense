import pytest

from app import cpcb, modelled


REAL_PROBE = cpcb.probe  # captured before the autouse fixture replaces it


@pytest.fixture()
def real_probe():
    return REAL_PROBE


REAL_FETCH_MISSING = modelled.fetch_missing


@pytest.fixture()
def real_fetch_missing():
    return REAL_FETCH_MISSING


@pytest.fixture(autouse=True)
def no_gap_fill(monkeypatch):
    """By default tests do not fetch modelled gap-fill rows over the network."""
    async def none(exclude):
        return []

    monkeypatch.setattr(modelled, "fetch_missing", none)


@pytest.fixture(autouse=True)
def no_real_probe(monkeypatch):
    """Tests never touch the real CPCB API; the probe gets its own test below."""
    async def fake(key):
        return "test request skipped in tests"

    monkeypatch.setattr(cpcb, "probe", fake)


@pytest.fixture(autouse=True)
def no_hourly_feed(monkeypatch):
    from app import last_hour

    monkeypatch.setattr(last_hour, "FEED_URL", "")
    monkeypatch.setattr(last_hour, "status", {"stations": 0, "error": None})


@pytest.fixture(autouse=True)
def fresh_openaq(monkeypatch):
    """OpenAQ caches are module-level; reset them and skip pacing so tests are instant and independent."""
    from app import openaq

    monkeypatch.setattr(openaq, "MIN_INTERVAL", 0.0)
    monkeypatch.setattr(openaq, "_locations", None)
    monkeypatch.setattr(openaq, "_latest_cache", {})
    monkeypatch.setattr(openaq, "_last_good", {})
