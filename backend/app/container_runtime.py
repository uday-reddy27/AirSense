import argparse
import os
import signal

from datetime import datetime, timezone

from pathlib import Path

from sqlalchemy.engine import URL


# ==================================================
# 1. DOCKER SECRET CONFIGURATION
# ==================================================

SECRET_DIR = Path("/run/secrets")


def read_secret(name):

    path = SECRET_DIR / name

    if not path.is_file():

        raise RuntimeError(
            f"Required secret is missing: {name}"
        )

    value = path.read_text(
        encoding="utf-8"
    ).rstrip("\r\n")

    if not value.strip():

        raise RuntimeError(
            f"Required secret is empty: {name}"
        )

    return value


# ==================================================
# 2. DATABASE CONFIGURATION
# ==================================================

def configure_database():

    url = URL.create(

        drivername="postgresql+psycopg",

        username="airsense_user",

        password=read_secret(
            "db_app_password"
        ),

        host=os.getenv(
            "DB_HOST",
            "db"
        ),

        port=int(
            os.getenv(
                "DB_PORT",
                "5432"
            )
        ),

        database="airsense_db"
    )

    os.environ["DATABASE_URL"] = (
        url.render_as_string(
            hide_password=False
        )
    )


# ==================================================
# 3. APPLICATION CONFIGURATION
# ==================================================

def configure_application(role):

    configure_database()

    os.environ["OPENWEATHER_API_KEY"] = (
        read_secret("openweather_key")
    )

    os.environ["DATA_MODE"] = "live"

    os.environ["AUTO_TRAIN_DEMO"] = "false"

    os.environ.pop(
        "MODEL_PATH",
        None
    )

    if role == "backend":

        os.environ["AIRSENSE_SECURITY"] = "on"

        os.environ["AIRSENSE_OPERATOR_PASSWORD"] = (
            read_secret("operator_password")
        )

        os.environ.setdefault(

            "AIRSENSE_SECURE_COOKIE",

            "false"
        )


# ==================================================
# 4. START FASTAPI BACKEND
# ==================================================

def start_backend():

    configure_application("backend")

    from .temporal import load_temporal_model

    from .forecast_store import model_version

    # Validate the advanced trained model before
    # declaring the backend available.

    load_temporal_model()

    model_version()

    from .main import app

    os.environ.pop(

        "AIRSENSE_OPERATOR_PASSWORD",

        None
    )

    if not app.state.security.enabled:

        raise RuntimeError(
            "Application security must be enabled."
        )

    print("AirSense container backend starting.")
    print("Database: PostgreSQL")
    print("Security: Enabled")
    print("Forecast engine: Residual XGBoost")
    print("Application port: 8000")

    import uvicorn

    uvicorn.run(

        app,

        host="0.0.0.0",

        port=8000,

        workers=1,

        proxy_headers=False,

        access_log=False
    )

    return 0


# ==================================================
# 5. START AUTOMATIC MONITORING
# ==================================================

def handle_shutdown(signum, frame):

    raise KeyboardInterrupt


def start_worker(once=False):

    configure_application("worker")

    from . import database as db

    from .monitoring import run_cycle

    from .operations import write_heartbeat

    from .worker_runtime import run_worker

    from .temporal import load_temporal_model

    from .forecast_store import model_version

    from sqlalchemy import inspect

    required_tables = {

        "predictions",

        "temporal_forecasts",

        "monitoring_logs",

        "worker_heartbeat"
    }

    try:

        if db.engine.dialect.name != "postgresql":

            raise RuntimeError(
                "PostgreSQL is required."
            )

        available = set(

            inspect(db.engine).get_table_names()
        )

        if not required_tables.issubset(
            available
        ):

            raise RuntimeError(
                "Required database tables are missing."
            )

        load_temporal_model()

        model_version()

        # Translate Docker SIGTERM into the worker's
        # existing graceful shutdown mechanism.

        signal.signal(
            signal.SIGTERM,
            handle_shutdown
        )

        return run_worker(

            db,

            run_cycle,

            write_heartbeat,

            once
        )

    except KeyboardInterrupt:

        return 0

    finally:

        db.engine.dispose()


# ==================================================
# 6. WORKER HEALTH CHECK
# ==================================================

def worker_health():

    configure_database()

    from . import database as db

    from sqlalchemy import text

    try:

        with db.engine.connect() as connection:

            row = connection.execute(

                text(

                    "SELECT updated_at, payload "
                    "FROM worker_heartbeat "
                    "WHERE id = 1"
                )

            ).mappings().first()

        if row is None:

            return 1

        timestamp = row["updated_at"]

        if timestamp.tzinfo is None:

            timestamp = timestamp.replace(

                tzinfo=timezone.utc
            )

        age = (

            datetime.now(timezone.utc)

            - timestamp

        ).total_seconds()

        state = row["payload"].get(
            "state"
        )

        healthy = (

            state in {"idle", "running"}

            and 0 <= age <= 300
        )

        return 0 if healthy else 1

    finally:

        db.engine.dispose()


# ==================================================
# 7. COMMAND LINE ENTRY POINT
# ==================================================

def main():

    parser = argparse.ArgumentParser(

        description="AirSense Docker runtime"
    )

    parser.add_argument(

        "service",

        choices=[

            "backend",

            "worker",

            "worker-health"
        ]
    )

    parser.add_argument(

        "--once",

        action="store_true"
    )

    args = parser.parse_args()

    try:

        if args.service == "backend":

            return start_backend()

        if args.service == "worker":

            return start_worker(
                args.once
            )

        return worker_health()

    except Exception as exc:

        print(

            "Container operation failed: "

            f"{type(exc).__name__}",

            flush=True
        )

        return 1


if __name__ == "__main__":

    raise SystemExit(main())