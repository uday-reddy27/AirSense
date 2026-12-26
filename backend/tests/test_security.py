import pytest
from fastapi.testclient import TestClient

from app import main, notify
from app.cache import redact


@pytest.mark.parametrize("url", [
    "https://evil.example\\@fcm.googleapis.com/x",
    "https://evil.example:443\\@web.push.apple.com/x",
    "https://evil.example\\.notify.windows.com/x",
    "https://user@fcm.googleapis.com/x",
    "https://fcm.googleapis.com:8080/x",
    "http://fcm.googleapis.com/x",
    "https://fcm.googleapis.com.evil.example/x",
    "https://fcm.googleapis.com /x",
])
def test_push_address_cannot_reach_other_hosts(url):
    assert not notify.allowed_endpoint(url)


@pytest.mark.parametrize("url", [
    "https://fcm.googleapis.com/fcm/send/abc:DEF",
    "https://updates.push.services.mozilla.com/wpush/v2/abc",
    "https://web.push.apple.com/QAbc",
    "https://wns2-sg2p.notify.windows.com/w/?token=abc",
])
def test_real_push_services_still_work(url):
    assert notify.allowed_endpoint(url)


def test_security_headers_and_no_cross_origin():
    r = TestClient(main.app).get("/api/health", headers={"Origin": "http://localhost:5173", "X-Request-ID": "x" * 500})
    assert "script-src 'self';" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY" and r.headers["strict-transport-security"]
    assert "access-control-allow-origin" not in r.headers
    assert len(r.headers["x-request-id"]) == 12


def test_large_bodies_are_refused():
    client = TestClient(main.app)
    assert client.post("/api/client-error", content=b"x" * 40_000).status_code == 413
    assert client.post("/api/client-error", json={"message": "boom"}).status_code == 204


def test_strict_limit_on_client_errors():
    client = TestClient(main.app)
    codes = [client.post("/api/client-error", json={"message": "m"}, headers={"cf-connecting-ip": "9.9.9.9"}).status_code for _ in range(12)]
    assert codes.count(204) == 10 and codes[-1] == 429


def test_keys_are_hidden_in_error_text():
    assert redact("403 for url 'https://x/y?api-key=SECRET&limit=1'") == "403 for url 'https://x/y?api-key=***&limit=1'"
