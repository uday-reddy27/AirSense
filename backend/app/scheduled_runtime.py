"""Secure scheduler adapter for the unified AirSense application."""

import asyncio
import hmac
import logging
import os
import re

from starlette.responses import JSONResponse

from .cloud_runtime import DeferredApplication

from .unified_runtime import UnifiedApplication


VERSION = "13.8.3"

PREFIX = "/internal/scheduler/"

HEADER = b"x-airsense-scheduler-token"

SLUGS = {

    "hyderabad",

    "delhi",

    "mumbai",

    "bengaluru",

    "chennai",

    "kolkata"
}

logger = logging.getLogger(
    "airsense.scheduler"
)


# ==================================================
# 1. SCHEDULER SECURITY
# ==================================================

def valid_token(token):

    return (

        isinstance(token, str)

        and re.fullmatch(
            r"[0-9a-f]{64}",
            token
        ) is not None
    )


def authenticated(headers, token):

    if not valid_token(token):

        return False

    supplied = [

        value

        for name, value in headers

        if name.lower() == HEADER
    ]

    if len(supplied) != 1:

        return False

    if len(supplied[0]) != 64:

        return False

    return hmac.compare_digest(

        supplied[0],

        token.encode("ascii")
    )


# ==================================================
# 2. LAZY SCHEDULED OPERATIONS
# ==================================================

def check_operation():

    from .scheduled_monitor import (
        check_scheduler
    )

    return check_scheduler()


def execute_operation(city):

    from .scheduled_monitor import (
        run_scheduled_city
    )

    return run_scheduled_city(city)


# ==================================================
# 3. SECURE SCHEDULER APPLICATION
# ==================================================

class ScheduledApplication:

    def __init__(

        self,

        app,

        runtime,

        enabled=False,

        token="",

        check=check_operation,

        execute=execute_operation

    ):

        self.app = app

        self.runtime = runtime

        self.enabled = enabled

        self.token = token

        self.check = check

        self.execute = execute


    async def respond(

        self,

        scope,

        receive,

        send,

        status,

        payload,

        extra_headers=None

    ):

        headers = {

            "Cache-Control": "no-store",

            "X-Content-Type-Options": "nosniff"
        }

        if extra_headers:

            headers.update(
                extra_headers
            )

        response = JSONResponse(

            payload,

            status_code=status,

            headers=headers
        )

        await response(

            scope,

            receive,

            send
        )


    async def __call__(

        self,

        scope,

        receive,

        send

    ):

        path = scope.get(
            "path",
            ""
        )

        # All normal website requests retain
        # the existing authentication and runtime.

        if (

            scope["type"] != "http"

            or not (

                path.startswith(PREFIX)

                or path == PREFIX.rstrip("/")

            )

        ):

            await self.app(

                scope,

                receive,

                send
            )

            return

        # ------------------------------------------
        # Disabled scheduler is not accessible
        # ------------------------------------------

        if not self.enabled:

            await self.respond(

                scope,

                receive,

                send,

                404,

                {"detail": "Not found"}
            )

            return

        # ------------------------------------------
        # Fail closed on invalid configuration
        # ------------------------------------------

        if not valid_token(self.token):

            await self.respond(

                scope,

                receive,

                send,

                503,

                {"status": "unavailable"}
            )

            return

        # ------------------------------------------
        # Require dedicated scheduler credential
        # ------------------------------------------

        if not authenticated(

            scope.get("headers", []),

            self.token
        ):

            await self.respond(

                scope,

                receive,

                send,

                401,

                {"detail": "Unauthorized"}
            )

            return

        # ------------------------------------------
        # Only POST is accepted
        # ------------------------------------------

        if scope["method"] != "POST":

            await self.respond(

                scope,

                receive,

                send,

                405,

                {"detail": "Method not allowed"},

                {"Allow": "POST"}
            )

            return

        # ------------------------------------------
        # Validate the requested operation
        # ------------------------------------------

        city = path.removeprefix(
            PREFIX
        )

        if city != "check" and city not in SLUGS:

            await self.respond(

                scope,

                receive,

                send,

                404,

                {"detail": "Not found"}
            )

            return

        if scope.get("query_string"):

            await self.respond(

                scope,

                receive,

                send,

                400,

                {"detail": "Query parameters not supported"}
            )

            return

        # ------------------------------------------
        # Handle AppSail cold starts
        # ------------------------------------------

        self.runtime.start_once()

        if self.runtime.status != "ready":

            await self.respond(

                scope,

                receive,

                send,

                503,

                {

                    "status": "not_ready",

                    "scheduler_version": VERSION
                },

                {"Retry-After": "5"}
            )

            return

        # ------------------------------------------
        # Execute the requested operation
        # ------------------------------------------

        try:

            if city == "check":

                result = await asyncio.to_thread(
                    self.check
                )

            else:

                result = await asyncio.to_thread(

                    self.execute,

                    city
                )

            status = (

                200

                if result.get("status") in {

                    "ready",

                    "completed",

                    "already_completed"

                }

                else 503
            )

            await self.respond(

                scope,

                receive,

                send,

                status,

                result
            )

        except Exception as exc:

            logger.error(

                "Scheduler request failed; type=%s",

                type(exc).__name__
            )

            await self.respond(

                scope,

                receive,

                send,

                503,

                {"status": "error"}
            )


# ==================================================
# 4. APPSAIL ENTRY POINT
# ==================================================

def main():

    import uvicorn

    logging.basicConfig(

        level=logging.INFO,

        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s: %(message)s"
        )
    )

    # Never log full provider request URLs.

    logging.getLogger(
        "httpx"
    ).setLevel(logging.CRITICAL + 1)

    logging.getLogger(
        "httpcore"
    ).setLevel(logging.CRITICAL + 1)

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

    runtime = DeferredApplication()

    unified = UnifiedApplication(

        directory,

        runtime=runtime
    )

    application = ScheduledApplication(

        app=unified,

        runtime=runtime,

        enabled=(

            os.environ.get(

                "AIRSENSE_SCHEDULER_ENABLED",

                "off"

            ).lower() == "on"
        ),

        token=os.environ.get(

            "AIRSENSE_SCHEDULER_TOKEN",

            ""
        )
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


if __name__ == "__main__":

    main()