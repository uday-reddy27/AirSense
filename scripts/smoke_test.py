import argparse
import http.cookiejar
import json
import urllib.error
import urllib.request

from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

BASE_URL = "http://127.0.0.1:8080"

TIMEOUT = 30


class SmokeTest:

    def __init__(self):

        self.cookies = http.cookiejar.CookieJar()

        self.client = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(
                self.cookies
            )
        )

        self.passed = 0

    def request(
        self,
        path,
        method="GET",
        payload=None,
        expected=200
    ):

        data = None

        headers = {
            "Origin": BASE_URL,
            "Accept": "application/json",
        }

        if payload is not None:

            data = json.dumps(
                payload
            ).encode("utf-8")

            headers["Content-Type"] = (
                "application/json"
            )

        request = urllib.request.Request(
            BASE_URL + path,
            data=data,
            headers=headers,
            method=method,
        )

        try:

            response = self.client.open(
                request,
                timeout=TIMEOUT
            )

        except urllib.error.HTTPError as error:

            response = error

        with response:

            status = response.status
            body = response.read()

            response_headers = dict(
                response.headers.items()
            )

        if status != expected:

            raise RuntimeError(
                f"{method} {path}: expected HTTP "
                f"{expected}, received HTTP {status}"
            )

        return body, response_headers

    def get_json(self, path):

        body, _ = self.request(path)

        return json.loads(body)

    def check(self, name, condition):

        if not condition:
            raise RuntimeError(
                f"FAILED: {name}"
            )

        self.passed += 1

        print(
            f"PASS {self.passed:02d}: {name}",
            flush=True
        )

    def run(self, write_test=False):

        password = (
            ROOT / "secrets/operator_password"
        ).read_text(
            encoding="utf-8"
        ).rstrip("\r\n")

        # 1. Frontend production build.

        html, _ = self.request("/")

        self.check(
            "React HTML is served by Nginx",
            b'id="root"' in html
            or b"id='root'" in html
        )

        # 2. Frontend health.

        body, _ = self.request("/healthz")

        self.check(
            "Nginx health endpoint",
            body.strip() == b"ok"
        )

        # 3. PostgreSQL-backed API health.

        health = self.get_json(
            "/api/health"
        )

        self.check(
            "FastAPI uses live mode and PostgreSQL",
            health.get("status") == "ok"
            and health.get("database_backend") == "postgresql"
            and health.get("data_mode") == "live"
        )

        # 4. Unauthenticated access.

        self.request(
            "/api/temporal/history",
            expected=401
        )

        self.check(
            "Protected API rejects anonymous access",
            True
        )

        # 5. Login.

        body, headers = self.request(
            "/api/auth/login",
            method="POST",
            payload={"password": password}
        )

        cookie_header = next(
            (
                value
                for key, value in headers.items()
                if key.lower() == "set-cookie"
            ),
            ""
        ).lower()

        self.check(
            "Operator login and HttpOnly session cookie",
            json.loads(body).get("authenticated") is True
            and "httponly" in cookie_header
            and "samesite=strict" in cookie_header
        )

        # 6. Supported cities.

        cities = self.get_json(
            "/api/cities"
        )

        self.check(
            "All six supported cities available",
            len(cities.get("cities", [])) == 6
        )

        # 7. Actual trained model report.

        model = self.get_json(
            "/api/temporal/model"
        )

        self.check(
            "75-feature temporal model available",
            model.get("feature_count") == 75
            and model.get("beats_persistence") is True
        )

        # 8. PostgreSQL history.

        history = self.get_json(
            "/api/temporal/history"
        )

        self.check(
            "Advanced forecast history is accessible",
            isinstance(history.get("items"), list)
        )

        # 9. Monitoring status.

        monitoring = self.get_json(
            "/api/monitoring/status"
        )

        self.check(
            "Six-city monitoring API works",
            len(monitoring.get("cities", [])) == 6
        )

        # 10. Worker health.

        worker = self.get_json(
            "/api/ops/worker"
        )

        self.check(
            "Worker health API is accessible",
            "state" in worker
        )

        # 11. Actual PostgreSQL analytics.

        today = datetime.now(
            timezone.utc
        ).date().isoformat()

        params = (
            f"?start={today}&end={today}&city=all"
        )

        analytics = self.get_json(
            "/api/analytics/summary" + params
        )

        self.check(
            "PostgreSQL analytics API works",
            "summary" in analytics
            and "evaluation" in analytics
            and len(analytics.get("cities", [])) == 6
        )

        # 12. CSV report.

        body, _ = self.request(
            "/api/analytics/export" + params
        )

        self.check(
            "CSV reporting endpoint works",
            b"absolute_error" in body
            and b"evaluation_status" in body
        )

        # 13. TreeSHAP report.

        explanation = self.get_json(
            "/api/analytics/explanation"
        )

        self.check(
            "TreeSHAP report is accessible",
            explanation.get("feature_count") == 75
            and len(
                explanation.get("importance", [])
            ) == 75
        )

        # 14. Security response headers.

        _, headers = self.request(
            "/api/auth/status"
        )

        normalized = {
            key.lower(): value.lower()
            for key, value in headers.items()
        }

        self.check(
            "Security response headers are present",
            normalized.get("x-content-type-options") == "nosniff"
            and normalized.get("x-frame-options") == "deny"
            and "no-store" in normalized.get("cache-control", "")
        )

        # Optional database-write test.
        # Run only against the disposable CI database.

        if write_test:

            payload = {
                "city": "CI test",
                "measurements": {
                    "pm25": 45,
                    "pm10": 85,
                    "no2": 25,
                    "so2": 10,
                    "co": 550,
                    "o3": 35,
                    "temperature": 28,
                    "humidity": 60,
                    "wind_speed": 3,
                    "pressure": 1010,
                }
            }

            body, _ = self.request(
                "/api/predict",
                method="POST",
                payload=payload
            )

            prediction = json.loads(body)

            self.check(
                "Manual inference writes to PostgreSQL",
                "id" in prediction
                and 0 <= prediction["aqi"] <= 500
            )

            history = self.get_json(
                "/api/history?limit=200"
            )

            self.check(
                "Saved prediction can be retrieved",
                any(
                    row.get("id") == prediction["id"]
                    for row in history.get("items", [])
                )
            )

        # Logout and verify session invalidation.

        self.request(
            "/api/auth/logout",
            method="POST"
        )

        self.request(
            "/api/temporal/history",
            expected=401
        )

        self.check(
            "Logout revokes authenticated access",
            True
        )

        print(
            f"\nAll {self.passed} smoke checks passed."
        )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--write-test",
        action="store_true",
        help="Test a database write using disposable CI data."
    )

    args = parser.parse_args()

    if args.write_test:

        import os

        if os.getenv("GITHUB_ACTIONS") != "true":

            raise SystemExit(
                "Database write test is restricted to CI."
            )

    SmokeTest().run(
        write_test=args.write_test
    )


if __name__ == "__main__":
    main()