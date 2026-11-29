
import time
import unittest

from datetime import timedelta

from types import SimpleNamespace

from unittest.mock import Mock, patch

from fastapi import FastAPI

from fastapi.testclient import TestClient

from sqlalchemy import create_engine

from sqlalchemy.orm import Session

from sqlalchemy.pool import StaticPool

from app import database as db

from app import operations

from app import forecast_store as store

from app.security import (

    install_security,

    COOKIE_NAME,

    MAX_BODY_BYTES
)


# ==================================================
# 1. AUTHENTICATION AND SECURITY TESTS
# ==================================================

class SecurityTests(unittest.TestCase):

    def setUp(self):

        app = FastAPI()

        @app.get("/api/private")
        def private():

            return {"status": "ok"}

        @app.post("/api/private")
        def private_post():

            return {"status": "ok"}

        @app.post("/api/temporal/run")
        def forecast():

            return {"status": "ok"}

        self.password = (

            "Mock-test-password-2026"
        )

        self.origin = (

            "http://127.0.0.1:5173"
        )

        self.security = install_security(

            app,

            enabled=True,

            password=self.password,

            origins=[self.origin]
        )

        self.client = TestClient(
            app
        )

        self.addCleanup(
            self.client.close
        )


    def login(self):

        return self.client.post(

            "/api/auth/login",

            headers={

                "Origin": self.origin
            },

            json={

                "password": self.password
            }
        )


    # ----------------------------------------------
    # Test 1: Authentication, logout and expiration
    # ----------------------------------------------

    def test_login_logout_and_expiration(self):

        response = self.client.get(

            "/api/private"
        )

        self.assertEqual(
            response.status_code,
            401
        )

        response = self.login()

        self.assertEqual(
            response.status_code,
            200
        )

        cookie = response.headers[
            "set-cookie"
        ].lower()

        self.assertIn(
            "httponly",
            cookie
        )

        self.assertIn(
            "samesite=strict",
            cookie
        )

        response = self.client.get(

            "/api/private"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertEqual(

            response.headers["cache-control"],

            "no-store"
        )

        self.assertEqual(

            response.headers[
                "x-content-type-options"
            ],

            "nosniff"
        )

        token = self.client.cookies.get(
            COOKIE_NAME
        )

        response = self.client.post(

            "/api/auth/logout",

            headers={
                "Origin": self.origin
            }
        )

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertFalse(

            self.security.authenticated(
                token
            )
        )

        self.assertEqual(

            self.client.get(
                "/api/private"
            ).status_code,

            401
        )

        # Verify expired sessions are rejected.

        self.login()

        token = self.client.cookies.get(
            COOKIE_NAME
        )

        self.security.sessions[token] = (

            time.monotonic() - 1
        )

        self.assertEqual(

            self.client.get(
                "/api/private"
            ).status_code,

            401
        )


    # ----------------------------------------------
    # Test 2: Origin and CSRF protection
    # ----------------------------------------------

    def test_origin_protection(self):

        self.login()

        self.assertEqual(

            self.client.post(
                "/api/private"
            ).status_code,

            403
        )

        self.assertEqual(

            self.client.post(

                "/api/private",

                headers={

                    "Origin": "https://example.invalid"
                }

            ).status_code,

            403
        )

        self.assertEqual(

            self.client.post(

                "/api/private",

                headers={

                    "Origin": self.origin
                }

            ).status_code,

            200
        )


    # ----------------------------------------------
    # Test 3: Login rate limiting
    # ----------------------------------------------

    def test_login_rate_limit(self):

        for _ in range(5):

            response = self.client.post(

                "/api/auth/login",

                headers={

                    "Origin": self.origin
                },

                json={

                    "password": "incorrect"
                }
            )

            self.assertEqual(

                response.status_code,

                401
            )

        response = self.login()

        self.assertEqual(

            response.status_code,

            429
        )

        self.assertEqual(

            response.headers["retry-after"],

            "60"
        )


    # ----------------------------------------------
    # Test 4: Expensive API rate limiting
    # ----------------------------------------------

    def test_expensive_rate_limit(self):

        self.login()

        for _ in range(12):

            response = self.client.post(

                "/api/temporal/run",

                headers={

                    "Origin": self.origin
                }
            )

            self.assertEqual(

                response.status_code,

                200
            )

        response = self.client.post(

            "/api/temporal/run",

            headers={

                "Origin": self.origin
            }
        )

        self.assertEqual(

            response.status_code,

            429
        )


    # ----------------------------------------------
    # Test 5: Request-body size restriction
    # ----------------------------------------------

    def test_request_body_limit(self):

        self.login()

        response = self.client.post(

            "/api/private",

            headers={

                "Origin": self.origin
            },

            content=b"x" * (
                MAX_BODY_BYTES + 1
            )
        )

        self.assertEqual(

            response.status_code,

            413
        )


# ==================================================
# 2. FORECAST CACHE AND WORKER HEALTH TESTS
# ==================================================

class OperationsTests(unittest.TestCase):

    def setUp(self):

        engine = create_engine(

            "sqlite://",

            poolclass=StaticPool,

            connect_args={

                "check_same_thread": False
            }
        )

        self.addCleanup(
            engine.dispose
        )

        engine_patch = patch.object(

            db,

            "engine",

            engine
        )

        engine_patch.start()

        self.addCleanup(
            engine_patch.stop
        )

        version_patch = patch.object(

            store,

            "model_version",

            return_value="a" * 64
        )

        version_patch.start()

        self.addCleanup(
            version_patch.stop
        )

        db.Base.metadata.create_all(
            engine
        )

        self.engine = engine


    # ----------------------------------------------
    # Test 6: Cache hit avoids provider calls
    # ----------------------------------------------

    def test_cache_hit(self):

        now = operations.utcnow()

        observed = (

            now.replace(

                minute=0,

                second=0,

                microsecond=0
            )

            - timedelta(hours=1)
        )

        with Session(
            self.engine
        ) as session:

            session.add(

                store.TemporalRecord(

                    city="Hyderabad",

                    observed_at=observed.isoformat(),

                    model_version="a" * 64,

                    created_at=now,

                    payload={

                        "city": "Hyderabad",

                        "current_aqi": 100,

                        "predicted_aqi": 120,

                        "target_at": (

                            observed

                            + timedelta(hours=24)

                        ).isoformat(),

                        "category": "Moderate"
                    }
                )
            )

            session.commit()

        provider = Mock()

        with patch.object(

            operations,

            "utcnow",

            return_value=now
        ):

            result = operations.get_or_generate(

                "Hyderabad",

                forecast_fn=provider
            )

        self.assertTrue(
            result["cache_hit"]
        )

        self.assertTrue(
            result["reused"]
        )

        provider.assert_not_called()


    # ----------------------------------------------
    # Test 7: Stale forecasts cannot be reused
    # ----------------------------------------------

    def test_stale_cache(self):

        now = operations.utcnow()

        observed = now - timedelta(
            hours=7
        )

        record = SimpleNamespace(

            observed_at=observed.isoformat(),

            created_at=observed,

            payload={

                "current_aqi": 100,

                "predicted_aqi": 120,

                "target_at": (

                    observed

                    + timedelta(hours=24)

                ).isoformat()
            }
        )

        self.assertFalse(

            operations.cache_eligible(

                record,

                now
            )
        )


    # ----------------------------------------------
    # Test 8: Worker heartbeat status
    # ----------------------------------------------

    def test_worker_heartbeat(self):

        self.assertEqual(

            operations.worker_status()["state"],

            "not_started"
        )

        operations.write_heartbeat({

            "state": "idle",

            "active_city": None
        })

        result = operations.worker_status()

        self.assertEqual(

            result["state"],

            "idle"
        )

        self.assertTrue(
            result["fresh"]
        )

        operations.write_heartbeat({

            "state": "stopped",

            "active_city": None
        })

        result = operations.worker_status()

        self.assertEqual(

            result["state"],

            "stopped"
        )

        self.assertFalse(
            result["fresh"]
        )


if __name__ == "__main__":

    unittest.main()