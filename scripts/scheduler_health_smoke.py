"""Read-only verification of AirSense scheduler health."""

import argparse
import getpass
import http.cookiejar
import json
import sys

import urllib.error
import urllib.request

from urllib.parse import urlsplit


EXPECTED_CITIES = {
    "Hyderabad",
    "Delhi",
    "Mumbai",
    "Bengaluru",
    "Chennai",
    "Kolkata"
}


class NoRedirect(
    urllib.request.HTTPRedirectHandler
):

    def redirect_request(
        self,
        req,
        fp,
        code,
        msg,
        headers,
        newurl
    ):

        return None


def run(origin):

    parsed = urlsplit(origin)

    if (

        parsed.scheme != "https"

        or not parsed.hostname

        or parsed.username

        or parsed.password

        or origin != "https://" + parsed.netloc
    ):

        raise ValueError(
            "Exact HTTPS origin required"
        )

    opener = urllib.request.build_opener(

        NoRedirect(),

        urllib.request.HTTPCookieProcessor(
            http.cookiejar.CookieJar()
        )
    )

    def request(path, method="GET", body=None):

        headers = {

            "Accept": "*/*",

            "Origin": origin
        }

        if body is not None:

            headers["Content-Type"] = (
                "application/json"
            )

        req = urllib.request.Request(

            origin + path,

            method=method,

            headers=headers,

            data=(

                json.dumps(body).encode("utf-8")

                if body is not None

                else b""

                if method == "POST"

                else None
            )
        )

        try:

            response = opener.open(
                req,
                timeout=25
            )

        except urllib.error.HTTPError as exc:

            response = exc

        with response:

            raw = response.read(1_000_001)

            if len(raw) > 1_000_000:

                raise RuntimeError(
                    "Response too large"
                )

            print(
                method,
                path,
                "HTTP",
                response.code
            )

            return (
                response.code,
                response.headers,
                raw
            )

    def require(condition, message):

        if not condition:

            raise RuntimeError(message)

    def decode(raw):

        return json.loads(
            raw.decode("utf-8")
        )

    # ----------------------------------------------
    # 1. Anonymous access must be rejected.
    # ----------------------------------------------

    for path in (

        "/api/ops/worker",

        "/api/ops/scheduler",

        "/api/ops/scheduler/view"
    ):

        code, _, _ = request(path)

        require(

            code == 401,

            "Anonymous health access not rejected"
        )

    password = getpass.getpass(
        "AirSense operator password: "
    )

    code, _, _ = request(

        "/api/auth/login",

        method="POST",

        body={"password": password}
    )

    require(
        code == 200,
        "Authentication failed"
    )

    del password

    try:

        # ------------------------------------------
        # 2. Scheduler health API
        # ------------------------------------------

        code, headers, raw = request(
            "/api/ops/scheduler"
        )

        require(
            code == 200,
            "Scheduler health failed"
        )

        require(

            "no-store" in headers.get(
                "Cache-Control", ""
            ),

            "Health response must not be cached"
        )

        report = decode(raw)

        require(

            report["mode"] == "scheduled",

            "Unexpected monitoring mode"
        )

        require(

            report["enabled"] is True,

            "Scheduler is disabled"
        )

        require(

            set(
                row["city"]
                for row in report["cities"]
            ) == EXPECTED_CITIES,

            "Unexpected supported city list"
        )

        require(

            len(report["hourly_history"]) == 24,

            "Invalid hourly history length"
        )

        require(

            report["last_24_hours"]["expected"]
                == 144,

            "Invalid coverage denominator"
        )

        print(
            "Scheduler state:",
            report["state"]
        )

        print(

            "Completed cities:",

            report["completed_cities"],

            "/",

            report["expected_cities"]
        )

        print(

            "24-hour coverage:",

            report["last_24_hours"][
                "coverage_percent"
            ],

            "%"
        )

        # ------------------------------------------
        # 3. Existing worker endpoint compatibility
        # ------------------------------------------

        code, _, raw = request(
            "/api/ops/worker"
        )

        require(
            code == 200,
            "Worker compatibility endpoint failed"
        )

        worker = decode(raw)

        require(

            worker["mode"] == "scheduled",

            "Legacy worker endpoint not adapted"
        )

        require(

            worker["fresh"] ==
                (
                    worker["completed_cities"]
                    == worker["expected_cities"]
                ),

            "Invalid worker health calculation"
        )

        # ------------------------------------------
        # 4. Authenticated HTML dashboard
        # ------------------------------------------

        code, headers, raw = request(
            "/api/ops/scheduler/view"
        )

        require(
            code == 200,
            "Monitoring dashboard unavailable"
        )

        require(

            "text/html" in headers.get(
                "Content-Type", ""
            ),

            "Invalid dashboard content type"
        )

        require(

            b"Scheduled Monitoring" in raw,

            "Dashboard HTML missing"
        )

    finally:

        code, _, _ = request(

            "/api/auth/logout",

            method="POST"
        )

        require(
            code == 200,
            "Logout failed"
        )

    # ----------------------------------------------
    # 5. Confirm protection after logout
    # ----------------------------------------------

    code, _, _ = request(
        "/api/ops/scheduler"
    )

    require(

        code == 401,

        "Scheduler health accessible after logout"
    )

    print()
    print(
        "Scheduler health smoke checks passed."
    )
    print(
        "No forecasting jobs were executed."
    )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("origin")

    args = parser.parse_args()

    try:

        run(args.origin)

        return 0

    except Exception as exc:

        print(

            "Scheduler health smoke test failed:",

            type(exc).__name__,

            file=sys.stderr
        )

        return 1


if __name__ == "__main__":

    raise SystemExit(main())