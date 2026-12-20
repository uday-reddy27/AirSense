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
