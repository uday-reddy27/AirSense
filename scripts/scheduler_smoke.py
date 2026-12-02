"""Secure smoke test for AirSense scheduler endpoints."""

import argparse
import getpass
import json
import sys
import time

import urllib.error
import urllib.request

from urllib.parse import urlsplit


CITIES = (

    "hyderabad",

    "delhi",

    "mumbai",

    "bengaluru",

    "chennai",

    "kolkata"
)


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


def run(origin, city=None):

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

    token = getpass.getpass(
        "AirSense scheduler token: "
    )

    opener = urllib.request.build_opener(
        NoRedirect()
    )

    def request(
        path,
        method="GET",
        secret=None
    ):

        headers = {

            "Accept": "application/json"
        }

        if secret is not None:

            headers[
                "X-AirSense-Scheduler-Token"
            ] = secret

        req = urllib.request.Request(

            origin + path,

            method=method,

            headers=headers,

            data=(
                b""
                if method == "POST"
                else None
            )
        )

        started = time.perf_counter()

        try:

            response = opener.open(

                req,

                timeout=28
            )

        except urllib.error.HTTPError as exc:

            response = exc

        with response:

            raw = response.read(
                1000001
            )

            if len(raw) > 1000000:

                raise RuntimeError(
                    "Unexpected response size"
                )

            elapsed = (

                time.perf_counter()

                - started
            )

            print(

                method,

                path,

                "HTTP",

                response.code,

                f"({elapsed:.3f}s)"
            )

            try:

                payload = json.loads(raw)

            except ValueError:

                payload = {}

            return (

                response.code,

                payload
            )

    # ----------------------------------------------
    # 1. Wait for application readiness
    # ----------------------------------------------

    deadline = time.monotonic() + 120

    while True:

        code, payload = request(
            "/ready"
        )

        if (

            code == 200

            and payload.get("status") == "ready"
        ):

            break

        if time.monotonic() >= deadline:

            raise RuntimeError(
                "Application readiness timed out"
            )

        time.sleep(5)

    # ----------------------------------------------
    # 2. Reject unauthenticated requests
    # ----------------------------------------------

    prefix = "/internal/scheduler/"

    code, _ = request(

        prefix + "check",

        method="POST"
    )

    if code != 401:

        raise RuntimeError(
            "Unauthenticated scheduler check not rejected"
        )

    # ----------------------------------------------
    # 3. Reject incorrect credentials
    # ----------------------------------------------

    invalid = (

        "b" * 64

        if token != "b" * 64

        else "c" * 64
    )

    code, _ = request(

        prefix + "check",

        method="POST",

        secret=invalid
    )

    if code != 401:

        raise RuntimeError(
            "Incorrect scheduler token not rejected"
        )

    # ----------------------------------------------
    # 4. Verify valid scheduler credentials
    # ----------------------------------------------

    code, payload = request(

        prefix + "check",

        method="POST",

        secret=token
    )

    if (

        code != 200

        or payload.get("status") != "ready"
    ):

        raise RuntimeError(
            "Scheduler preflight failed"
        )

    print(
        "Scheduler authentication and preflight passed."
    )

    # ----------------------------------------------
    # 5. Read-only is the default
    # ----------------------------------------------

    if city is None:

        print(
            "No scheduled forecasts executed."
        )

        return

    # ----------------------------------------------
    # 6. Explicit live execution
    # ----------------------------------------------

    confirmation = input(

        f"Type RUN to execute {city}: "

    ).strip()

    if confirmation != "RUN":

        print("Cancelled.")

        return

    code, first = request(

        prefix + city,

        method="POST",

        secret=token
    )

    if (

        code != 200

        or first.get("status") not in {

            "completed",

            "already_completed"
        }
    ):

        raise RuntimeError(
            "Scheduled city execution failed"
        )

    print(
        "First result:",
        json.dumps(first)
    )

    # ----------------------------------------------
    # 7. Verify repeated execution is idempotent
    # ----------------------------------------------

    code, second = request(

        prefix + city,

        method="POST",

        secret=token
    )

    if (

        code != 200

        or second.get("status")
            != "already_completed"

        or first.get("slot_utc")
            != second.get("slot_utc")

        or first.get("forecast_id")
            != second.get("forecast_id")
    ):

        raise RuntimeError(
            "Hourly duplicate prevention not verified"
        )

    print(
        "Repeated result:",
        json.dumps(second)
    )

    print(
        "Scheduled execution and duplicate prevention passed."
    )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "origin"
    )

    parser.add_argument(

        "--city",

        choices=CITIES
    )

    args = parser.parse_args()

    try:

        run(

            args.origin,

            args.city
        )

        return 0

    except Exception as exc:

        print(

            "Scheduler smoke test failed:",

            type(exc).__name__,

            file=sys.stderr
        )

        return 1


if __name__ == "__main__":

    raise SystemExit(main())