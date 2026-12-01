import tempfile
import threading
import time
import unittest

from pathlib import Path

from fastapi import FastAPI

from fastapi.responses import JSONResponse

from fastapi.testclient import TestClient

from app.cloud_runtime import DeferredApplication

from app.unified_runtime import UnifiedApplication


# ==================================================
# 1. UNIFIED RUNTIME TESTS
# ==================================================

class UnifiedRuntimeTests(unittest.TestCase):

    def setUp(self):

        self.tmp = tempfile.TemporaryDirectory()

        self.addCleanup(
            self.tmp.cleanup
        )

        self.parent = Path(
            self.tmp.name
        )

        self.dist = self.parent / "dist"

        self.dist.mkdir()

        (self.dist / "assets").mkdir()

        (self.dist / "index.html").write_text(

            '<html>'
            '<script type="module" '
            'src="/assets/app.js"></script>'
            'AirSense'
            '</html>',

            encoding="utf-8"
        )

        (
            self.dist / "assets" / "app.js"
        ).write_text(

            'console.log("AirSense");',

            encoding="utf-8"
        )

        (
            self.dist / "assets" / "app.css"
        ).write_text(

            "body { color: black; }",

            encoding="utf-8"
        )

        (
            self.dist / "assets" / "app.js.map"
        ).write_text(

            "private source map",

            encoding="utf-8"
        )

        (
            self.dist / "assets" / ".env"
        ).write_text(

            "private",

            encoding="utf-8"
        )

        (
            self.parent / "secret.js"
        ).write_text(

            "outside secret",

            encoding="utf-8"
        )

        self.release = threading.Event()

        self.loaded = threading.Event()

        self.disposed = threading.Event()

        inner = FastAPI()


        @inner.get("/api/health")
        def health():

            return {
                "status": "ok"
            }


        @inner.post("/api/auth/login")
        def login():

            response = JSONResponse({

                "authenticated": True
            })

            response.set_cookie(

                "airsense_session",

                "test",

                secure=True,

                httponly=True,

                samesite="strict"
            )

            return response


        def load():

            self.loaded.set()

            if not self.release.wait(4):

                raise RuntimeError(
                    "Test initialization timed out"
                )

            return inner, self.disposed.set


        self.runtime = DeferredApplication(
            load
        )

        self.app = UnifiedApplication(

            self.dist,

            self.runtime
        )

        self.client = TestClient(

            self.app,

            base_url="https://testserver"
        )

        self.client.__enter__()

        self.addCleanup(

            self.client.__exit__,

            None,

            None,

            None
        )

        self.addCleanup(
            self.release.set
        )


    # ----------------------------------------------
    # Wait for application readiness
    # ----------------------------------------------

    def ready(self):

        self.release.set()

        deadline = time.monotonic() + 3

        while time.monotonic() < deadline:

            response = self.client.get(
                "/ready"
            )

            if response.status_code == 200:

                return

            time.sleep(0.01)

        self.fail(
            "Runtime did not become ready"
        )


    # ----------------------------------------------
    # Test 1: React HTML serving
    # ----------------------------------------------

    def test_root_serves_html_and_starts_loading(self):

        response = self.client.get("/")

        self.assertEqual(

            response.status_code,

            200
        )

        self.assertIn(

            "AirSense",

            response.text
        )

        self.assertIn(

            "text/html",

            response.headers["content-type"]
        )

        self.assertEqual(

            response.headers["cache-control"],

            "no-store"
        )

        self.assertTrue(
            self.loaded.wait(1)
        )

        self.assertEqual(

            self.client.get("/ready").status_code,

            503
        )


    # ----------------------------------------------
    # Test 2: JavaScript and CSS content types
    # ----------------------------------------------

    def test_javascript_and_css_types(self):

        assets = [

            ("app.js", "javascript"),

            ("app.css", "text/css")
        ]

        for name, content_type in assets:

            response = self.client.get(
                "/assets/" + name
            )

            self.assertEqual(

                response.status_code,

                200
            )

            self.assertIn(

                content_type,

                response.headers["content-type"]
            )

            self.assertEqual(

                response.headers[
                    "x-content-type-options"
                ],

                "nosniff"
            )


    # ----------------------------------------------
    # Test 3: HEAD requests
    # ----------------------------------------------

    def test_head(self):

        response = self.client.head("/")

        self.assertEqual(

            response.status_code,

            200
        )

        self.assertEqual(

            response.content,

            b""
        )


    # ----------------------------------------------
    # Test 4: Missing assets
    # ----------------------------------------------

    def test_missing_asset_is_not_index(self):

        response = self.client.get(
            "/assets/missing.js"
        )

        self.assertEqual(

            response.status_code,

            404
        )

        self.assertNotIn(

            "<html>",

            response.text
        )


    # ----------------------------------------------
    # Test 5: Protect hidden files and source maps
    # ----------------------------------------------

    def test_no_source_maps_or_hidden_files(self):

        paths = [

            "/assets/app.js.map",

            "/assets/.env"
        ]

        for path in paths:

            self.assertEqual(

                self.client.get(path).status_code,

                404
            )


    # ----------------------------------------------
    # Test 6: Directory traversal protection
    # ----------------------------------------------

    def test_traversal_and_symlink(self):

        self.assertIsNone(

            self.app._safe_file(
                "../secret.js"
            )
        )

        self.assertIsNone(

            self.app._safe_file(
                "assets/../../secret.js"
            )
        )

        self.assertIsNone(

            self.app._safe_file(
                "assets/\\secret.js"
            )
        )

        try:

            (
                self.dist / "assets" / "secret.js"
            ).symlink_to(

                self.parent / "secret.js"
            )

        except OSError:

            # Windows may restrict symlink creation.

            return

        self.assertEqual(

            self.client.get(
                "/assets/secret.js"
            ).status_code,

            404
        )


    # ----------------------------------------------
    # Test 7: Reject static POST requests
    # ----------------------------------------------

    def test_static_post_rejected(self):

        self.assertEqual(

            self.client.post("/").status_code,

            405
        )

        self.assertEqual(

            self.client.post(
                "/assets/app.js"
            ).status_code,

            405
        )


    # ----------------------------------------------
    # Test 8: API initialization protection
    # ----------------------------------------------

    def test_api_remains_fail_closed(self):

        response = self.client.get(
            "/api/health"
        )

        self.assertEqual(

            response.status_code,

            503
        )

        self.assertEqual(

            response.json()["status"],

            "loading"
        )


    # ----------------------------------------------
    # Test 9: FastAPI route forwarding
    # ----------------------------------------------

    def test_api_and_health_forwarded(self):

        self.ready()

        self.assertEqual(

            self.client.get(
                "/health"
            ).json()["status"],

            "ready"
        )

        self.assertEqual(

            self.client.get(
                "/api/health"
            ).json(),

            {"status": "ok"}
        )

        self.assertEqual(

            self.client.get(
                "/api/nonexistent"
            ).status_code,

            404
        )

        self.assertEqual(

            self.client.get(
                "/nonexistent"
            ).status_code,

            404
        )


    # ----------------------------------------------
    # Test 10: Preserve authentication cookies
    # ----------------------------------------------

    def test_auth_cookie_preserved(self):

        self.ready()

        response = self.client.post(
            "/api/auth/login"
        )

        self.assertEqual(

            response.json(),

            {"authenticated": True}
        )

        cookie = response.headers[
            "set-cookie"
        ].lower()

        for flag in [

            "secure",

            "httponly",

            "samesite=strict"
        ]:

            self.assertIn(
                flag,
                cookie
            )


    # ----------------------------------------------
    # Test 11: Missing frontend validation
    # ----------------------------------------------

    def test_missing_frontend_rejected(self):

        with self.assertRaises(RuntimeError):

            UnifiedApplication(

                self.parent / "missing",

                self.runtime
            )


    # ----------------------------------------------
    # Test 12: Graceful shutdown
    # ----------------------------------------------

    def test_shutdown_preserved(self):

        self.ready()

        event = threading.Event()

        other = UnifiedApplication(

            self.dist,

            DeferredApplication(

                lambda: (
                    FastAPI(),
                    event.set
                )
            )
        )

        with TestClient(other) as client:

            deadline = time.monotonic() + 3

            while time.monotonic() < deadline:

                if client.get(
                    "/ready"
                ).status_code == 200:

                    break

                time.sleep(0.01)

            else:

                self.fail(
                    "Other runtime not ready"
                )

        self.assertTrue(
            event.is_set()
        )


# ==================================================
# 2. TEST ENTRY POINT
# ==================================================

if __name__ == "__main__":

    unittest.main(
        verbosity=2
    )