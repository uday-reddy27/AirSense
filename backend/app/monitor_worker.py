
import argparse
import getpass
import os
import time

from datetime import (
    datetime,
    timedelta,
    timezone
)

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool


# ==================================================
# 1. MONITORING CONFIGURATION
# ==================================================

LOCK_ID = 730071


# ==================================================
# 2. CALCULATE NEXT HOURLY EXECUTION
# ==================================================

def next_run(now):

    slot = now.replace(
        minute=10,
        second=0,
        microsecond=0
    )

    if slot > now:
        return slot

    return slot + timedelta(hours=1)


# ==================================================
# 3. PREVENT OVERLAPPING WORKER EXECUTIONS
# ==================================================

def locked_cycle(engine, run_cycle):

    # Use a dedicated non-pooled connection.
    # Closing it releases the PostgreSQL session lock.

    lock_engine = create_engine(
        engine.url,

        poolclass=NullPool,

        isolation_level="AUTOCOMMIT",

        hide_parameters=True,

        connect_args={
            "connect_timeout": 10
        }
    )

    try:

        with lock_engine.connect() as conn:

            acquired = conn.execute(

                text(
                    "SELECT pg_try_advisory_lock(:key)"
                ),

                {
                    "key": LOCK_ID
                }

            ).scalar_one()

            if not acquired:

                print(
                    "Another monitoring cycle "
                    "is active; skipped.",
                    flush=True
                )

                return None

            return run_cycle()

    finally:

        lock_engine.dispose()


# ==================================================
# 4. MAIN MONITORING WORKER
# ==================================================

def main():

    parser = argparse.ArgumentParser(
        description="AirSense hourly monitor"
    )

    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one monitoring cycle and exit"
    )

    args = parser.parse_args()

    # Use existing secure PostgreSQL configuration.

    from .run_postgres import (
        configure_postgres,
        verify_database
    )

    configure_postgres()

    key = getpass.getpass(
        "OpenWeather API key: "
    ).strip()

    if not key:

        raise SystemExit(
            "OpenWeather API key is required."
        )

    os.environ["OPENWEATHER_API_KEY"] = key

    os.environ["DATA_MODE"] = "live"

    os.environ.pop(
        "MODEL_PATH",
        None
    )

    # Import application modules only after
    # configuring database credentials.

    from . import database as db

    from .monitoring import run_cycle

    from .temporal import load_temporal_model

    from .forecast_store import model_version

    # Verify all dependencies before monitoring.

    try:

        verify_database()

        if db.engine.dialect.name != "postgresql":

            raise RuntimeError(
                "PostgreSQL required"
            )

        db.Base.metadata.create_all(
            db.engine
        )

        load_temporal_model()

        model_version()

    except Exception as exc:

        raise SystemExit(

            "Monitor initialization failed "
            f"({type(exc).__name__}). "

            "Check database, model and permissions."

        ) from None

    print(
        "AirSense monitoring worker started.",
        flush=True
    )

    # ----------------------------------------------
    # Execute immediately, then once every hour.
    # ----------------------------------------------

    try:

        while True:

            try:

                print(

                    "\nCycle:",

                    datetime.now(
                        timezone.utc
                    ).isoformat(),

                    flush=True
                )

                counts = locked_cycle(
                    db.engine,
                    run_cycle
                )

                if counts is not None:

                    print(
                        "Result:",
                        counts,
                        flush=True
                    )

                failed = (
                    counts is None
                    or counts["error"] > 0
                )

            except Exception as exc:

                print(

                    "Cycle failed "
                    f"({type(exc).__name__}); "
                    "no credentials logged.",

                    flush=True
                )

                failed = True

            # Exit after one cycle during testing.

            if args.once:

                return 1 if failed else 0

            # Schedule the next execution.

            now = datetime.now(
                timezone.utc
            )

            slot = next_run(now)

            print(

                "Next cycle:",

                slot.astimezone().isoformat(),

                flush=True
            )

            # Sleep in short intervals so that
            # Ctrl+C can stop the worker easily.

            while True:

                remaining = (

                    slot
                    - datetime.now(timezone.utc)

                ).total_seconds()

                if remaining <= 0:
                    break

                time.sleep(
                    min(remaining, 30)
                )

    except KeyboardInterrupt:

        print(
            "\nMonitoring stopped.",
            flush=True
        )

        return 0

    finally:

        db.engine.dispose()


# ==================================================
# 5. COMMAND LINE ENTRY POINT
# ==================================================

if __name__ == "__main__":

    raise SystemExit(main())