
import argparse
import getpass
import os
import secrets
import time

from datetime import datetime, timezone

from sqlalchemy import create_engine, text

from sqlalchemy.pool import NullPool

from .monitor_worker import (

    LOCK_ID,

    next_run
)


# ==================================================
# 1. HEARTBEAT CONFIGURATION
# ==================================================

HEARTBEAT_INTERVAL = 30


def utcnow():

    return datetime.now(timezone.utc)


# ==================================================
# 2. MONITORING RUNTIME
# ==================================================

def run_worker(
    db,
    run_cycle,
    write_heartbeat,
    once
):

    lock_engine = create_engine(

        db.engine.url,

        poolclass=NullPool,

        isolation_level="AUTOCOMMIT",

        hide_parameters=True,

        connect_args={

            "connect_timeout": 10
        }
    )

    instance = secrets.token_hex(8)

    state = {

        "instance": instance,

        "state": "idle",

        "active_city": None,

        "started_at": utcnow().isoformat(),

        "cycle_started_at": None,

        "last_completed_at": None,

        "next_run_at": None,

        "last_result": None
    }

    try:

        with lock_engine.connect() as connection:

            acquired = connection.execute(

                text(

                    "SELECT pg_try_advisory_lock(:key)"
                ),

                {"key": LOCK_ID}

            ).scalar_one()

            if not acquired:

                print(

                    "Another monitoring worker "
                    "holds the worker lock."
                )

                return 1

            backend_pid = connection.execute(

                text("SELECT pg_backend_pid()")

            ).scalar_one()


            # Verify that the dedicated PostgreSQL
            # lock connection has not been replaced.

            def check_lock():

                if connection.invalidated:

                    raise RuntimeError(
                        "Worker lock connection lost."
                    )

                pid = connection.execute(

                    text("SELECT pg_backend_pid()")

                ).scalar_one()

                if pid != backend_pid:

                    raise RuntimeError(
                        "Worker lock session changed."
                    )


            def heartbeat():

                check_lock()

                write_heartbeat(
                    state
                )


            # The callback is invoked before each
            # city's forecasting attempt.

            def progress(city):

                state["active_city"] = city

                heartbeat()


            print(

                "AirSense enhanced monitoring "
                "worker started.",

                flush=True
            )

            try:

                while True:

                    state["state"] = "running"

                    state["active_city"] = None

                    state["next_run_at"] = None

                    state["cycle_started_at"] = (

                        utcnow().isoformat()
                    )

                    heartbeat()

                    print(

                        "\nCycle:",

                        state["cycle_started_at"],

                        flush=True
                    )

                    result = run_cycle(

                        progress=progress
                    )

                    state["last_result"] = result

                    state["last_completed_at"] = (

                        utcnow().isoformat()
                    )

                    state["active_city"] = None

                    state["state"] = "idle"

                    heartbeat()

                    print(

                        "Cycle result:",

                        result,

                        flush=True
                    )

                    if once:

                        return (

                            1 if result["error"] else 0
                        )


                    # Calculate the next hourly slot.

                    slot = next_run(
                        utcnow()
                    )

                    state["next_run_at"] = (

                        slot.isoformat()
                    )

                    heartbeat()

                    print(

                        "Next cycle:",

                        slot.astimezone().isoformat(),

                        flush=True
                    )


                    # Record heartbeat during idle
                    # periods every 30 seconds.

                    while True:

                        remaining = (

                            slot - utcnow()

                        ).total_seconds()

                        if remaining <= 0:

                            break

                        time.sleep(

                            min(

                                remaining,

                                HEARTBEAT_INTERVAL
                            )
                        )

                        heartbeat()

            except KeyboardInterrupt:

                print(

                    "\nMonitoring worker stopped.",

                    flush=True
                )

                return 0

            finally:

                # Only write the stopped state if
                # the original lock session remains
                # available.

                try:

                    state["state"] = "stopped"

                    state["active_city"] = None

                    state["next_run_at"] = None

                    heartbeat()

                except Exception:

                    print(

                        "Final heartbeat could not "
                        "be recorded.",

                        flush=True
                    )

        # Closing the dedicated connection
        # releases the PostgreSQL session lock.

    finally:

        lock_engine.dispose()


# ==================================================
# 3. SECURE WORKER STARTUP
# ==================================================

def main():

    parser = argparse.ArgumentParser(

        description="AirSense enhanced monitor"
    )

    parser.add_argument(

        "--once",

        action="store_true",

        help="Run one cycle and exit"
    )

    args = parser.parse_args()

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

    from . import database as db

    from .monitoring import run_cycle

    from .operations import write_heartbeat

    from .temporal import load_temporal_model

    from .forecast_store import model_version

    try:

        verify_database()

        if db.engine.dialect.name != "postgresql":

            raise RuntimeError(

                "PostgreSQL is required."
            )

        db.Base.metadata.create_all(

            db.engine
        )

        from .provider_cache import provider_cache
        provider_cache().health()

        load_temporal_model()

        model_version()

        return run_worker(

            db,

            run_cycle,

            write_heartbeat,

            args.once
        )

    except Exception as exc:

        print(

            "Monitoring runtime failed "

            f"({type(exc).__name__}).",

            flush=True
        )

        return 1

    finally:

        db.engine.dispose()


if __name__ == "__main__":

    raise SystemExit(main())