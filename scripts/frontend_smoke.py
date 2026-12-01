"""Read-only smoke test for the deployed AirSense dashboard."""

import argparse
import http.cookiejar
import sys
import urllib.error
import urllib.request

from html.parser import HTMLParser

from urllib.parse import (
    urlsplit,
    urljoin
)


# ==================================================
# 1. DISABLE AUTOMATIC HTTP REDIRECTS
# ==================================================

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


# ==================================================
# 2. PARSE COMPILED FRONTEND ASSETS
# ==================================================

class Assets(HTMLParser):

    def __init__(self):

        super().__init__()

        self.urls = []

        self.scripts = 0


    def handle_starttag(self, tag, attrs):

        attributes = dict(attrs)

        if (
            tag == "script"
            and attributes.get("type") == "module"
            and attributes.get("src")
        ):

            self.urls.append((

                attributes["src"],

                "javascript"
            ))

            self.scripts += 1

        if (
            tag == "link"
            and attributes.get("rel") == "stylesheet"
            and attributes.get("href")
        ):

            self.urls.append((

                attributes["href"],

                "text/css"
            ))

        if (
            tag == "link"
            and attributes.get("rel") == "modulepreload"
            and attributes.get("href")
        ):

            self.urls.append((

                attributes["href"],

                "javascript"
            ))


# ==================================================
# 3. EXECUTE FRONTEND VERIFICATION
# ==================================================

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

            "Supply an exact HTTPS origin "
            "without a trailing slash"
        )

    opener = urllib.request.build_opener(

        NoRedirect(),

        urllib.request.HTTPCookieProcessor(

            http.cookiejar.CookieJar()
        )
    )


    # ----------------------------------------------
    # Perform HTTP requests
    # ----------------------------------------------

    def fetch(path):

        request = urllib.request.Request(

            origin + path,

            headers={
                "Accept": "*/*"
            }
        )

        try:

            response = opener.open(

                request,

                timeout=25
            )

        except urllib.error.HTTPError as exc:

            response = exc

        with response:

            raw = response.read(
                16_000_001
            )

            if len(raw) > 16_000_000:

                raise RuntimeError(
                    "Unexpectedly large response"
                )

            print(

                "GET",

                path,

                "HTTP",

                response.code
            )

            return (

                response.code,

                response.headers,

                raw
            )


    # ----------------------------------------------
    # Verify dashboard HTML
    # ----------------------------------------------

    status, headers, raw = fetch("/")

    if (
        status != 200
        or "text/html" not in headers.get(
            "Content-Type",
            ""
        )
        or "no-store" not in headers.get(
            "Cache-Control",
            ""
        )
    ):

        raise RuntimeError(
            "Dashboard did not return uncached HTML"
        )

    parser = Assets()

    parser.feed(
        raw.decode("utf-8")
    )

    if not parser.scripts:

        raise RuntimeError(
            "No compiled Vite module script found"
        )


    # ----------------------------------------------
    # Verify compiled JavaScript and CSS assets
    # ----------------------------------------------

    for source, kind in dict.fromkeys(parser.urls):

        url = urlsplit(

            urljoin(

                origin + "/",

                source
            )
        )

        if (
            (url.scheme, url.netloc)
            != (parsed.scheme, parsed.netloc)
            or not url.path.startswith("/assets/")
        ):

            raise RuntimeError(
                "Unexpected non-local build asset"
            )

        path = url.path + (

            "?" + url.query

            if url.query

            else ""
        )

        code, headers, raw = fetch(path)

        if (
            code != 200
            or kind not in headers.get(
                "Content-Type",
                ""
            )
            or not raw
            or raw.lstrip().lower().startswith(
                b"<!doctype html"
            )
        ):

            raise RuntimeError(
                "Invalid compiled asset response"
            )


    # ----------------------------------------------
    # Verify missing assets return HTTP 404
    # ----------------------------------------------

    code, headers, raw = fetch(

        "/assets/airsense-smoke-nonexistent.js"
    )

    if (
        code != 404
        or "text/html" in headers.get(
            "Content-Type",
            ""
        )
    ):

        raise RuntimeError(

            "Missing asset returned HTML "
            "or wrong status"
        )

    print(

        "Dashboard HTML, compiled assets and "
        "missing-asset handling passed."
    )


# ==================================================
# 4. COMMAND LINE ENTRY POINT
# ==================================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser(

        description="AirSense frontend cloud smoke test"
    )

    parser.add_argument(

        "origin",

        help="Exact AirSense HTTPS origin"
    )

    args = parser.parse_args()

    try:

        run(args.origin)

    except Exception as exc:

        message = (

            str(exc)

            if isinstance(
                exc,
                (RuntimeError, ValueError)
            )

            else type(exc).__name__
        )

        print(

            "Frontend smoke test failed:",

            message,

            file=sys.stderr
        )

        sys.exit(1)