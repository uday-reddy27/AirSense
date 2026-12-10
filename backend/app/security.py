import asyncio
import hashlib
import hmac
import logging
import os
import secrets
import threading
import time

from collections import deque
from urllib.parse import urlsplit

from sqlalchemy.exc import SQLAlchemyError

from fastapi import APIRouter, Request

from fastapi.responses import JSONResponse

from starlette.datastructures import MutableHeaders

from starlette.exceptions import HTTPException

from fastapi.exception_handlers import (
    http_exception_handler
)


# ==================================================
# 1. SECURITY CONFIGURATION
# ==================================================

logger = logging.getLogger(__name__)

COOKIE_NAME = "airsense_session"

SESSION_SECONDS = 8 * 60 * 60

MAX_SESSIONS = 128

MAX_BODY_BYTES = 32768

MAX_RATE_KEYS = 4096

RATE_WINDOW = 60

DEFAULT_ORIGINS = (
    "http://127.0.0.1:5173,"
    "http://localhost:5173,"
    "http://127.0.0.1:8000,"
    "http://localhost:8000"
)

PUBLIC_PATHS = {
    "/api/health",
    "/api/auth/status",
    "/api/auth/login"
}

EXPENSIVE_PATHS = {
    "/api/temporal/run",
    "/api/temporal/forecast",
    "/api/observations",
    "/api/monitor",
    "/api/predict"
}


# Exact method/path allowlist. Unknown and future routes remain private.
PUBLIC_READ_PATHS = frozenset({
    "/api/cities", "/api/model", "/api/observations",
    "/api/temporal/model", "/api/temporal/history",
    "/api/monitoring/status", "/api/monitoring/alerts", "/api/monitoring/logs",
    "/api/analytics/versions", "/api/analytics/summary",
    "/api/analytics/export", "/api/analytics/explanation",
    "/api/auth/status",
    "/api/nationwide/estimate", "/api/nationwide/search", "/api/nationwide/status",
    "/api/satellite/status", "/api/satellite/daily",
    "/api/firms/status", "/api/firms/snapshot",
    "/api/openaq/status", "/api/openaq/nearby", "/api/openaq/station",
    "/api/openaq/history", "/api/openaq/aqi",
    "/api/cpcb/cities", "/api/cpcb/latest", "/api/cpcb/history",
})
PUBLIC_POST_PATHS = frozenset({"/api/predict", "/api/temporal/run"})


def public_request(path, method):
    return ((method in {"GET", "HEAD", "OPTIONS"} and path in PUBLIC_READ_PATHS)
            or (method in {"POST", "OPTIONS"} and path in PUBLIC_POST_PATHS))


def public_access_setting():
    value = os.getenv("AIRSENSE_PUBLIC_ACCESS", "off").strip().lower()
    if value not in {"on", "off"}:
        raise RuntimeError("Invalid AIRSENSE_PUBLIC_ACCESS value.")
    return value == "on"


# ==================================================
# 2. SECURITY STATE
# ==================================================

class SecurityState:

    def __init__(
        self,
        enabled,
        password,
        origins,
        secure_cookie=False,
        store=None,
        public_access=False
    ):

        self.enabled = enabled
        self.public_access = public_access

        self.origins = set(origins)

        self.secure_cookie = secure_cookie
        self.store = store

        self.lock = threading.RLock()

        self.sessions = {}

        self.rates = {}

        self.salt = secrets.token_bytes(32)

        if enabled:

            if not 12 <= len(password) <= 256:

                raise RuntimeError(
                    "Operator password must contain "
                    "12 to 256 characters."
                )

            self.password_digest = self.digest(
                password
            )

        else:

            self.password_digest = b""


    def digest(self, password):

        return hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            self.salt,
            600000
        )


    def check_password(self, password):

        if not isinstance(password, str):

            return False

        if not 12 <= len(password) <= 256:

            return False

        return hmac.compare_digest(
            self.digest(password),
            self.password_digest
        )


    # ----------------------------------------------
    # Create and validate server-side sessions
    # ----------------------------------------------

    def _store_call(self, method, *args):
        try:
            return method(*args)
        except SQLAlchemyError as exc:
            # Never include SQL parameters, credentials or tokens in logs.
            logger.warning("Security storage unavailable: %s", type(exc).__name__)
            raise HTTPException(503, "Security service temporarily unavailable.") from None

    def create_session(self):
        if self.store is not None:
            return self._store_call(self.store.create_session, SESSION_SECONDS)

        now = time.monotonic()

        with self.lock:

            expired = [
                token
                for token, expires
                in self.sessions.items()
                if expires <= now
            ]

            for token in expired:

                self.sessions.pop(token, None)

            if len(self.sessions) >= MAX_SESSIONS:

                return None

            token = secrets.token_urlsafe(32)

            self.sessions[token] = (
                now + SESSION_SECONDS
            )

            return token


    def authenticated(self, token):

        if not self.enabled:

            return True

        if self.store is not None:
            return self._store_call(self.store.is_valid, token)

        if not token or len(token) > 128:

            return False

        with self.lock:

            expires = self.sessions.get(token)

            if expires is None:

                return False

            if expires <= time.monotonic():

                self.sessions.pop(token, None)

                return False

            return True


    def revoke(self, token):
        if self.store is not None:
            self._store_call(self.store.revoke_session, token)
            return


        with self.lock:

            self.sessions.pop(token, None)


    # ----------------------------------------------
    # Bounded sliding-window rate limiting
    # ----------------------------------------------

    def allow(self, client, bucket, limit):
        if self.store is not None:
            # Single-operator deployment: share limits across all instances.
            # Do not trust caller-supplied X-Forwarded-For values.
            return self._store_call(
                self.store.allow_request, bucket, "operator-global", limit, RATE_WINDOW
            )


        now = time.monotonic()

        cutoff = now - RATE_WINDOW

        key = (client, bucket)

        with self.lock:

            if (
                key not in self.rates
                and len(self.rates) >= MAX_RATE_KEYS
            ):

                expired = [
                    item
                    for item, events
                    in self.rates.items()
                    if not events or events[-1] <= cutoff
                ]

                for item in expired:

                    self.rates.pop(item, None)

                if len(self.rates) >= MAX_RATE_KEYS:

                    return False

            events = self.rates.setdefault(
                key,
                deque()
            )

            while events and events[0] <= cutoff:

                events.popleft()

            if len(events) >= limit:

                return False

            events.append(now)

            return True


# ==================================================
# 3. SECURITY MIDDLEWARE
# ==================================================

class SecurityMiddleware:

    def __init__(self, app, security):

        self.app = app

        self.security = security


    async def __call__(
        self,
        scope,
        receive,
        send
    ):

        if (
            scope["type"] != "http"
            or not self.security.enabled
        ):

            await self.app(scope, receive, send)

            return

        request = Request(scope)

        path = request.url.path

        method = request.method.upper()

        security = self.security

        protected = (

            path == "/api"

            or path.startswith("/api/")

            or path.startswith("/docs")

            or path.startswith("/redoc")

            or path == "/openapi.json"

            or path == "/monitoring"
        )


        # Add headers to normal and rejected responses.

        async def secure_send(message):

            if message["type"] == "http.response.start":

                headers = MutableHeaders(
                    scope=message
                )

                headers["X-Content-Type-Options"] = (
                    "nosniff"
                )

                headers["X-Frame-Options"] = "DENY"

                headers["Referrer-Policy"] = (
                    "strict-origin-when-cross-origin"
                )

                headers["Permissions-Policy"] = (
                    "camera=(), microphone=(), "
                    "geolocation=()"
                )

                if protected:

                    headers["Cache-Control"] = (
                        "no-store"
                    )

            await send(message)


        async def reject(
            status,
            detail,
            headers=None
        ):

            response = JSONResponse(

                {"detail": detail},

                status_code=status,

                headers=headers
            )

            await response(
                scope,
                receive,
                secure_send
            )


        if not protected:

            await self.app(
                scope,
                receive,
                secure_send
            )

            return


        # ------------------------------------------
        # Identify client using the connection peer
        # ------------------------------------------

        client = (
            request.client.host
            if request.client
            else "unknown"
        )


        anonymous = security.public_access and public_request(path, method)

        try:
            # ------------------------------------------
            # General API rate limit
            # ------------------------------------------

            if not (security.store is not None and path == "/api/health" and method in {"GET", "HEAD"}) and not await asyncio.to_thread(
                security.allow, client, "public-general" if anonymous else "general", 240
            ):

                await reject(
                    429,
                    "Too many requests.",
                    {"Retry-After": "60"}
                )

                return


            # ------------------------------------------
            # Cross-site request protection
            # ------------------------------------------

            origin = request.headers.get("origin")

            if (
                origin is not None
                and origin not in security.origins
            ):

                await reject(
                    403,
                    "Untrusted request origin."
                )

                return

            if method not in {
                "GET",
                "HEAD",
                "OPTIONS"
            }:

                if origin not in security.origins:

                    await reject(
                        403,
                        "Trusted request origin required."
                    )

                    return


            # ------------------------------------------
            # Require authentication
            # ------------------------------------------

            token = request.cookies.get(
                COOKIE_NAME
            )

            if path not in PUBLIC_PATHS and not anonymous:

                if not await asyncio.to_thread(security.authenticated, token):

                    await reject(
                        401,
                        "Authentication required."
                    )

                    return


            # ------------------------------------------
            # Login brute-force protection
            # ------------------------------------------

            if (
                path == "/api/auth/login"
                and method == "POST"
            ):

                if not await asyncio.to_thread(security.allow, client, "login", 5):

                    await reject(
                        429,
                        "Too many login attempts.",
                        {"Retry-After": "60"}
                    )

                    return


            # ------------------------------------------
            # Expensive operations protection
            # ------------------------------------------

            # Separate public budgets from operator traffic. Cloud budgets
            # are deployment-wide, not based on spoofable forwarded headers.
            if anonymous and method != "OPTIONS":
                bucket, limit = {
                    "/api/observations": ("public-provider", 12),
                    "/api/nationwide/status": ("public-environment-status", 20),
                    "/api/openaq/status": ("public-environment-status", 20),
                    "/api/satellite/status": ("public-environment-status", 20),
                    "/api/nationwide/estimate": ("public-nationwide", 12),
                    "/api/nationwide/search": ("public-nationwide", 12),
                    "/api/satellite/daily": ("public-satellite", 4),
                    "/api/firms/status": ("public-environment-status", 20),
                    "/api/firms/snapshot": ("public-firms", 6),
                    "/api/openaq/nearby": ("public-openaq", 8),
                    "/api/openaq/station": ("public-openaq", 8),
                    "/api/openaq/history": ("public-openaq", 8),
                    "/api/openaq/aqi": ("public-openaq", 8),
                    "/api/cpcb/latest": ("public-cpcb", 30),
                    "/api/cpcb/history": ("public-cpcb", 30),
                    "/api/predict": ("public-inference", 30),
                    "/api/temporal/run": ("public-forecast-read", 60),
                    "/api/analytics/summary": ("public-analytics", 20),
                    "/api/analytics/export": ("public-analytics", 20),
                }.get(path, (None, 0))
                if bucket and not await asyncio.to_thread(security.allow, client, bucket, limit):
                    await reject(429, "Public request limit reached. Try again shortly.", {"Retry-After": "60"})
                    return

            if not anonymous and path.rstrip("/") in EXPENSIVE_PATHS:

                if not await asyncio.to_thread(security.allow, client, "expensive", 12):

                    await reject(
                        429,
                        "Forecast request limit reached.",
                        {"Retry-After": "60"}
                    )

                    return


        except HTTPException as exc:
            await reject(exc.status_code, exc.detail, exc.headers)
            return

        # ------------------------------------------
        # Limit request-body size
        # ------------------------------------------

        if method in {
            "POST",
            "PUT",
            "PATCH",
            "DELETE"
        }:

            length = request.headers.get(
                "content-length"
            )

            if length is not None:

                try:

                    length = int(length)

                except ValueError:

                    await reject(
                        400,
                        "Invalid content length."
                    )

                    return

                if length < 0:

                    await reject(
                        400,
                        "Invalid content length."
                    )

                    return

                if length > MAX_BODY_BYTES:

                    await reject(
                        413,
                        "Request body too large."
                    )

                    return


            # Validate the actual body as well.
            # This protects against chunked requests.

            async def collect():

                chunks = []

                size = 0

                while True:

                    message = await receive()

                    if (
                        message["type"]
                        == "http.disconnect"
                    ):

                        return None

                    chunk = message.get(
                        "body",
                        b""
                    )

                    size += len(chunk)

                    if size > MAX_BODY_BYTES:

                        raise OverflowError

                    chunks.append(chunk)

                    if not message.get(
                        "more_body",
                        False
                    ):

                        return b"".join(chunks)


            try:

                body = await asyncio.wait_for(
                    collect(),
                    timeout=10
                )

            except OverflowError:

                await reject(
                    413,
                    "Request body too large."
                )

                return

            except asyncio.TimeoutError:

                await reject(
                    408,
                    "Request body timed out."
                )

                return

            if body is None:

                return

            replayed = False

            async def replay():

                nonlocal replayed

                if not replayed:

                    replayed = True

                    return {
                        "type": "http.request",
                        "body": body,
                        "more_body": False
                    }

                return await receive()

            await self.app(
                scope,
                replay,
                secure_send
            )

        else:

            await self.app(
                scope,
                receive,
                secure_send
            )


# ==================================================
# 4. AUTHENTICATION ROUTES
# ==================================================

def authentication_router(security):

    router = APIRouter(

        prefix="/api/auth",

        tags=["Authentication"]
    )


    @router.get("/status")
    def status(request: Request):

        authenticated = security.authenticated(

            request.cookies.get(COOKIE_NAME)
        )

        return {

            "enabled": security.enabled,

            "authenticated": authenticated,
            "public_access": security.public_access
        }


    @router.post("/login")
    async def login(request: Request):

        if not security.enabled:

            return {
                "authenticated": True
            }

        try:

            data = await request.json()

        except (ValueError, UnicodeError):

            return JSONResponse(

                {"detail": "Invalid login request."},

                status_code=400
            )

        if not isinstance(data, dict):

            return JSONResponse(

                {"detail": "Invalid login request."},

                status_code=400
            )

        # Run password hashing outside the event loop.

        valid = await asyncio.to_thread(

            security.check_password,

            data.get("password")
        )

        if not valid:

            return JSONResponse(

                {"detail": "Incorrect password."},

                status_code=401
            )

        # Revoke any previous browser session.

        await asyncio.to_thread(security.revoke, request.cookies.get(COOKIE_NAME))

        token = await asyncio.to_thread(security.create_session)

        if token is None:

            return JSONResponse(

                {"detail": "Session capacity reached."},

                status_code=503
            )

        response = JSONResponse({

            "authenticated": True
        })

        response.set_cookie(

            key=COOKIE_NAME,

            value=token,

            max_age=SESSION_SECONDS,

            httponly=True,

            secure=security.secure_cookie,

            samesite="strict",

            path="/"
        )

        return response


    @router.post("/logout")
    def logout(request: Request):

        security.revoke(

            request.cookies.get(COOKIE_NAME)
        )

        response = JSONResponse({

            "authenticated": False
        })

        response.delete_cookie(

            COOKIE_NAME,

            path="/",

            httponly=True,

            secure=security.secure_cookie,

            samesite="strict"
        )

        return response

    return router


# ==================================================
# 5. INSTALL APPLICATION SECURITY
# ==================================================

def install_security(

    app,

    enabled=None,

    password=None,

    origins=None,
    store=None
):

    if enabled is None:

        mode = os.getenv(

            "DATA_MODE",

            "demo"

        ).strip().lower()

        setting = os.getenv(

            "AIRSENSE_SECURITY",

            "off" if mode == "demo" else "on"

        ).strip().lower()

        if setting not in {"on", "off"}:

            raise RuntimeError(
                "Invalid AIRSENSE_SECURITY value."
            )

        enabled = setting == "on"

    if password is None:

        password = os.getenv(

            "AIRSENSE_OPERATOR_PASSWORD",

            ""
        )

    if origins is None:

        origins = [

            origin.strip()

            for origin in os.getenv(

                "AIRSENSE_ALLOWED_ORIGINS",

                DEFAULT_ORIGINS

            ).split(",")

            if origin.strip()
        ]

    cloud_setting = os.getenv("AIRSENSE_CLOUD_MODE", "off").strip().lower()
    if cloud_setting not in {"on", "off"}:
        raise RuntimeError("Invalid AIRSENSE_CLOUD_MODE value.")
    persistent = cloud_setting == "on" or store is not None
    if persistent:
        if not enabled:
            raise RuntimeError("Persistent security must be enabled.")
        if not origins:
            raise RuntimeError("At least one HTTPS origin is required.")
        for origin in origins:
            parts = urlsplit(origin)
            if (parts.scheme != "https" or not parts.hostname or parts.username
                    or parts.password or parts.path or parts.query or parts.fragment
                    or origin != f"https://{parts.netloc}" or "*" in origin):
                raise RuntimeError("Persistent security requires exact HTTPS origins.")
        if store is None:
            from . import database as db
            from .persistent_security import CappedPostgreSQLSecurityStore
            if not db.CLOUD_MODE:
                raise RuntimeError("Cloud database configuration must be enabled before import.")
            store = CappedPostgreSQLSecurityStore(db.engine)

    public_access = public_access_setting()
    if public_access and not enabled:
        raise RuntimeError("Public access requires application security to remain enabled.")

    security = SecurityState(

        enabled=enabled,

        password=password,

        origins=origins,

        store=store,
        public_access=public_access,

        secure_cookie=(

            persistent or os.getenv(

                "AIRSENSE_SECURE_COOKIE",

                "false"

            ).lower() == "true"
        )
    )

    app.state.security = security

    app.include_router(
        authentication_router(security)
    )

    app.add_middleware(

        SecurityMiddleware,

        security=security
    )


    # Avoid exposing provider failure details
    # through public-facing API responses.

    @app.exception_handler(HTTPException)
    async def safe_http_error(request, exc):

        if security.enabled and exc.status_code >= 500:

            return JSONResponse(

                {

                    "detail": (
                        "Service temporarily unavailable. "
                        "Check backend or monitoring logs."
                    )
                },

                status_code=exc.status_code
            )

        return await http_exception_handler(
            request,
            exc
        )

    return security