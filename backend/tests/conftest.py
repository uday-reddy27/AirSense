import pytest

from app import cpcb


REAL_PROBE = cpcb.probe  # captured before the autouse fixture replaces it


@pytest.fixture()
def real_probe():
    return REAL_PROBE


@pytest.fixture(autouse=True)
def no_real_probe(monkeypatch):
    """Tests never touch the real CPCB API; the probe gets its own test below."""
    async def fake(key):
        return "test request skipped in tests"

    monkeypatch.setattr(cpcb, "probe", fake)
