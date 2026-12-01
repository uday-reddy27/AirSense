"""Serve a built Vite dashboard and the existing deferred AirSense API."""

import os

from pathlib import Path

from starlette.responses import (
    FileResponse,
    PlainTextResponse
)

from .cloud_runtime import DeferredApplication


# ==================================================
# 1. STATIC FILE SECURITY CONFIGURATION
# ==================================================

STATIC_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": (
        "camera=(), microphone=(), geolocation=()"
    ),
}

ASSET_TYPES = {
    ".js",
    ".mjs",
    ".css",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".avif",
    ".gif",
    ".svg",
    ".ico",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf"
}

ROOT_PUBLIC = {
    "/favicon.ico",
    "/favicon.svg",
    "/vite.svg",
    "/logo.svg",
    "/robots.txt",
    "/manifest.webmanifest",
    "/apple-touch-icon.png"
}


# ==================================================
# 2. UNIFIED APPLICATION
# ==================================================

class UnifiedApplication:

    def __init__(self, directory, runtime=None):

        self.directory = Path(directory).resolve()

        self.runtime = (
            runtime
            if runtime is not None
            else DeferredApplication()
        )

        if not self._safe_file("index.html"):

            raise RuntimeError(
                "Compiled React index.html is missing"
            )

        if not (self.directory / "assets").is_dir():

            raise RuntimeError(
                "Compiled React assets directory is missing"
            )


    # ----------------------------------------------
    # Secure static file resolution
    # ----------------------------------------------

    def _safe_file(self, relative):

        parts = relative.split("/")

        if any(
            not part
            or part.startswith(".")
            or "\\" in part
            or ":" in part
            or "\x00" in part
            for part in parts
        ):

            return None

        try:

            candidate = self.directory.joinpath(
                *parts
            ).resolve(strict=True)

            if not candidate.is_relative_to(
                self.directory
            ):

                return None

            if not candidate.is_file():

                return None

            if any(
                part.startswith(".")
                for part in candidate.relative_to(
                    self.directory
                ).parts
            ):

                return None

            return candidate

        except (
            OSError,
            RuntimeError,
            ValueError
        ):

            return None


    # ----------------------------------------------
    # Unified ASGI request handling
    # ----------------------------------------------

    async def __call__(
        self,
        scope,
        receive,
        send
    ):

        # Preserve the original runtime lifecycle.

        if scope["type"] != "http":

            await self.runtime(
                scope,
                receive,
                send
            )

            return

        path = scope["path"]

        root = path in {
            "/",
            "/index.html"
        }

        asset = (
            path == "/assets"
            or path.startswith("/assets/")
        )

        # Forward API and backend routes directly
        # to the existing deferred FastAPI runtime.

        if not (
            root
            or asset
            or path in ROOT_PUBLIC
        ):

            await self.runtime(
                scope,
                receive,
                send
            )

            return

        method = scope["method"]

        headers = dict(STATIC_HEADERS)

        # Static files only support GET and HEAD.

        if method not in {"GET", "HEAD"}:

            response = PlainTextResponse(

                "Method not allowed",

                status_code=405,

                headers={
                    **headers,
                    "Allow": "GET, HEAD"
                }
            )

        else:

            relative = (
                "index.html"
                if root
                else path.lstrip("/")
            )

            file = self._safe_file(relative)

            # Prevent exposing source maps,
            # environment files and unknown file types.

            if (
                asset
                and Path(relative).suffix.lower()
                not in ASSET_TYPES
            ):

                file = None

            # Prevent symlinks from escaping
            # the frontend assets directory.

            if (
                asset
                and file is not None
                and not file.is_relative_to(
                    self.directory / "assets"
                )
            ):

                file = None

            if file is None:

                response = PlainTextResponse(

                    "Not found",

                    status_code=404,

                    headers=headers
                )

            else:

                if root:

                    # Start loading the FastAPI backend
                    # while the browser loads React.

                    self.runtime.start_once()

                    headers["Cache-Control"] = "no-store"

                response = FileResponse(

                    file,

                    headers=headers
                )

        await response(
            scope,
            receive,
            send
        )


# ==================================================
# 3. START UNIFIED CLOUD SERVER
# ==================================================

def main():

    import uvicorn

    directory = os.environ.get(

        "AIRSENSE_FRONTEND_DIR",

        "/app/frontend_dist"
    )

    port = int(

        os.environ.get(

            "X_ZOHO_CATALYST_LISTEN_PORT",

            "8000"
        )
    )

    application = UnifiedApplication(
        directory
    )

    uvicorn.run(

        application,

        host="0.0.0.0",

        port=port,

        workers=1,

        lifespan="on",

        proxy_headers=False,

        access_log=False,

        timeout_keep_alive=5,

        limit_concurrency=80
    )


# ==================================================
# 4. APPLICATION ENTRY POINT
# ==================================================

if __name__ == "__main__":

    main()