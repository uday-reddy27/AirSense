"""HTTP security contract tests; no database or network access required."""
import os
import secrets
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.security import COOKIE_NAME, MAX_BODY_BYTES, install_security

ORIGIN = "https://airsense.example.invalid"
PASSWORD = "Mock-test-password-2026"


def make_app(store):
    app = FastAPI()

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/private")
    def private():
        return {"status": "ok"}

    @app.post("/api/private")
    def private_post():
        return {"status": "ok"}

    @app.post("/api/temporal/run")
    def forecast():
        return {"status": "ok"}

    install_security(app, enabled=True, password=PASSWORD,
                     origins=[ORIGIN], store=store)
    return app


def login(client, password=PASSWORD):
    return client.post("/api/auth/login", headers={"Origin": ORIGIN},
                       json={"password": password})


def unavailable():
    return OperationalError("private SQL", {}, Exception("private secret"))


class CloudSecurityTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"AIRSENSE_CLOUD_MODE": "off"})
        env.start()
        self.addCleanup(env.stop)
        self.tokens = set()
        self.store = Mock()

        def create(ttl):
            token = secrets.token_urlsafe(32)
            self.tokens.add(token)
            return token

        self.store.create_session.side_effect = create
        self.store.is_valid.side_effect = lambda token: token in self.tokens
        self.store.revoke_session.side_effect = self.tokens.discard
        self.store.allow_request.return_value = True
        self.a = TestClient(make_app(self.store), base_url=ORIGIN)
        self.b = TestClient(make_app(self.store), base_url=ORIGIN)
        self.addCleanup(self.a.close)
        self.addCleanup(self.b.close)

    def test_private_requires_login(self):
        self.assertEqual(self.a.get("/api/private").status_code, 401)
        self.assertFalse(self.a.get("/api/auth/status").json()["authenticated"])

    def test_secure_cookie(self):
        result = login(self.a)
        self.assertEqual(result.status_code, 200)
        cookie = result.headers["set-cookie"].lower()
        for value in ("httponly", "secure", "samesite=strict", "max-age=28800"):
            self.assertIn(value, cookie)
        self.assertEqual(self.a.get("/api/private").status_code, 200)

    def test_shared_login_logout(self):
        self.assertEqual(login(self.a).status_code, 200)
        token = self.a.cookies.get(COOKIE_NAME)
        self.b.cookies.set(COOKIE_NAME, token)
        self.assertTrue(self.b.get("/api/auth/status").json()["authenticated"])
        self.assertEqual(self.b.post("/api/auth/logout", headers={"Origin": ORIGIN}).status_code, 200)
        self.assertEqual(self.a.get("/api/private").status_code, 401)

    def test_shared_bucket_ignores_forwarded_header(self):
        self.a.get("/api/auth/status", headers={"X-Forwarded-For": "192.0.2.1"})
        self.b.get("/api/auth/status", headers={"X-Forwarded-For": "192.0.2.2"})
        self.assertEqual(self.store.allow_request.call_args_list[0].args,
                         ("general", "operator-global", 240, 60))
        self.assertEqual(self.store.allow_request.call_args_list[1].args,
                         ("general", "operator-global", 240, 60))

    def test_origin_and_body_protection(self):
        self.assertEqual(login(self.a).status_code, 200)
        self.assertEqual(self.a.post("/api/private").status_code, 403)
        self.assertEqual(self.a.post("/api/private", headers={"Origin": "https://evil.invalid"}).status_code, 403)
        self.assertEqual(self.a.post("/api/private", headers={"Origin": ORIGIN},
                                    content=b"x" * (MAX_BODY_BYTES + 1)).status_code, 413)
        self.assertEqual(self.a.post("/api/private", headers={"Origin": ORIGIN}).status_code, 200)

    def test_database_failure_rate_limit(self):
        self.store.allow_request.side_effect = unavailable()
        response = self.a.get("/api/private")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private secret", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.a.get("/api/health").status_code, 200)

    def test_database_failure_session_validation(self):
        self.store.is_valid.side_effect = unavailable()
        self.assertEqual(self.a.get("/api/private").status_code, 503)
        self.assertEqual(self.a.get("/api/auth/status").status_code, 503)

    def test_database_failure_session_creation(self):
        self.store.create_session.side_effect = unavailable()
        response = login(self.a)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("set-cookie", response.headers)

    def test_session_capacity(self):
        self.store.create_session.side_effect = None
        self.store.create_session.return_value = None
        response = login(self.a)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("set-cookie", response.headers)

    def test_cloud_requires_security_and_https_origin(self):
        for enabled, origins in ((False, [ORIGIN]), (True, ["http://localhost:8000"]), (True, [])):
            with self.subTest(enabled=enabled, origins=origins):
                with self.assertRaises(RuntimeError):
                    install_security(FastAPI(), enabled=enabled, password=PASSWORD,
                                     origins=origins, store=self.store)

    def test_cloud_mode_cannot_disable_security(self):
        with patch.dict(os.environ, {"AIRSENSE_CLOUD_MODE": "on"}):
            with self.assertRaises(RuntimeError):
                install_security(FastAPI(), enabled=False, password=PASSWORD, origins=[ORIGIN])

    def test_rate_limit_denial(self):
        self.store.allow_request.side_effect = lambda bucket, *_: bucket != "login"
        result = login(self.a)
        self.assertEqual(result.status_code, 429)
        self.assertEqual(result.headers["retry-after"], "60")
        self.store.create_session.assert_not_called()


if __name__ == "__main__":
    unittest.main()