"""Deferred, fail-closed Catalyst runtime. No ML imports at module import time."""
import asyncio
import json
import logging
import os
import uuid
from urllib.parse import urlsplit

logger = logging.getLogger("airsense.cloud")
VERSION = "13.6.0"


def configure_cloud():
    for key in ("DATABASE_URL", "OPENWEATHER_API_KEY", "AIRSENSE_OPERATOR_PASSWORD",
                "AIRSENSE_ALLOWED_ORIGINS"):
        if not os.environ.get(key, "").strip():
            raise RuntimeError(f"Missing required setting: {key}")
    password = os.environ["AIRSENSE_OPERATOR_PASSWORD"]
    if not 12 <= len(password) <= 256:
        raise RuntimeError("Invalid operator password length")
    origins = [s.strip() for s in os.environ["AIRSENSE_ALLOWED_ORIGINS"].split(",") if s.strip()]
    if not origins:
        raise RuntimeError("HTTPS origin required")
    for origin in origins:
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or origin != "https://" + parsed.netloc or "*" in origin):
            raise RuntimeError("Invalid HTTPS origin")
    os.environ.update(AIRSENSE_CLOUD_MODE="on", AIRSENSE_SECURITY="on",
                      AIRSENSE_SECURE_COOKIE="true", DATA_MODE="live",
                      AUTO_TRAIN_DEMO="false", CORS_ORIGINS=",".join(origins))
    os.environ.pop("MODEL_PATH", None)


def load_application():
    """Runs in a worker thread before the inner ASGI lifespan begins."""
    logger.info("Validating cloud configuration")
    configure_cloud()
    logger.info("Importing cloud database module")
    from . import database as db
    try:
        from sqlalchemy import inspect
        from .persistent_security import CappedPostgreSQLSecurityStore
        if not db.CLOUD_MODE or db.DATABASE_BACKEND != "postgresql":
            raise RuntimeError("Cloud PostgreSQL required")
        logger.info("Checking database schema and security store")
        required = {"predictions", "temporal_forecasts", "monitoring_logs",
                    "worker_heartbeat", "auth_sessions", "auth_rate_limits"}
        if not required.issubset(inspect(db.engine).get_table_names(schema="public")):
            raise RuntimeError("Required database tables missing; run schema migration")
        CappedPostgreSQLSecurityStore(db.engine).health()
        logger.info("Loading trained model")
        from .temporal import load_temporal_model
        from .forecast_store import model_version
        bundle = load_temporal_model()
        if len(bundle["features"]) != 75 or bundle["report"]["beats_persistence"] is not True:
            raise RuntimeError("Trained model validation failed")
        model_version()
        logger.info("Importing FastAPI application")
        from .main import app
        security = app.state.security
        if (not security.enabled or not security.secure_cookie
                or not isinstance(security.store, CappedPostgreSQLSecurityStore)):
            raise RuntimeError("Persistent authentication not active")
        return app, db.engine.dispose
    except BaseException:
        db.engine.dispose()
        raise
    finally:
        os.environ.pop("AIRSENSE_OPERATOR_PASSWORD", None)


class DeferredApplication:
    def __init__(self, loader=load_application):
        self.loader = loader
        self.instance_id = uuid.uuid4().hex[:12]
        self.status = "not_started"
        self.task = None
        self.stop = None
        self.app = None
        self.lifespan_state = {}

    async def initialize(self):
        dispose = None
        try:
            app, dispose = await asyncio.to_thread(self.loader)
            # Run the real FastAPI lifespan on the serving event loop.
            # This includes existing startup/shutdown handlers.
            logger.info("Starting FastAPI lifespan")
            async with app.router.lifespan_context(app) as state:
                self.lifespan_state = dict(state or {})
                self.app = app
                self.status = "ready"
                logger.info("AirSense application ready; instance=%s", self.instance_id)
                await self.stop.wait()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.status = "error"
            # Do not log raw exception messages that could contain credentials.
            logger.error("AirSense initialization failed: %s; instance=%s", type(exc).__name__, self.instance_id)
        finally:
            self.app = None
            self.lifespan_state = {}
            if self.status != "error":
                self.status = "stopped"
            if dispose is not None:
                await asyncio.to_thread(dispose)

    def start_once(self):
        if self.status == "not_started":
            self.status = "loading"
            self.stop = asyncio.Event()
            self.task = asyncio.create_task(self.initialize())

    async def respond(self, scope, send, status, payload, retry=False):
        data = json.dumps(payload, separators=(",", ":")).encode()
        headers = [(b"content-type", b"application/json"), (b"cache-control", b"no-store"),
                   (b"x-content-type-options", b"nosniff"), (b"content-length", str(len(data)).encode())]
        if retry:
            headers.append((b"retry-after", b"5"))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else data})

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                event = await receive()
                if event["type"] == "lifespan.startup":
                    # Uvicorn can bind immediately; first HTTP request starts loading.
                    await send({"type": "lifespan.startup.complete"})
                elif event["type"] == "lifespan.shutdown":
                    if self.task is not None:
                        self.stop.set()
                        # Wait for in-flight initialization and inner lifespan cleanup.
                        await self.task
                    await send({"type": "lifespan.shutdown.complete"})
                    return
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            return
        self.start_once()
        path, method = scope["path"], scope["method"]
        info = {"application": "AirSense", "runtime_version": VERSION,
                "instance_id": self.instance_id, "status": self.status}
        if path in {"/health", "/ready"} and method in {"GET", "HEAD"}:
            code = 200 if path == "/health" or self.status == "ready" else 503
            await self.respond(scope, send, code, info, retry=self.status == "loading" and code == 503)
            return
        if self.app is None or self.status != "ready":
            await self.respond(scope, send, 503, {"detail": "AirSense is not ready.", **info}, retry=self.status == "loading")
            return
        # Merge lifespan state into each forwarded request scope.
        scope = dict(scope)
        scope["state"] = {**scope.get("state", {}), **self.lifespan_state}
        await self.app(scope, receive, send)


def main():
    import uvicorn
    port = int(os.environ.get("X_ZOHO_CATALYST_LISTEN_PORT", "8000"))
    uvicorn.run(DeferredApplication(), host="0.0.0.0", port=port, workers=1,
                lifespan="on", proxy_headers=False, access_log=False,
                timeout_keep_alive=5, limit_concurrency=80)


if __name__ == "__main__":
    main()
