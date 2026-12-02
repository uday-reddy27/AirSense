"""One-shot AirSense cloud monitoring execution."""

import argparse
import getpass
import logging
import os
import sys
import time

from datetime import datetime, timezone


# ==================================================
# 1. CONFIGURATION
# ==================================================

VERSION = "13.8.2"

REQUIRED_TABLES = {
    "predictions",
    "temporal_forecasts",
    "monitoring_logs",
    "worker_heartbeat",
    "auth_sessions",
    "auth_rate_limits"
}

logger = logging.getLogger(
    "airsense.cloud_monitor"
)


# ==================================================
# 2. UTC TIME
# ==================================================

def utcnow():

    return datetime.now(
        timezone.utc
    ).isoformat()


# ==================================================
# 3. CLOUD ENVIRONMENT CONFIGURATION
# ==================================================

def configure_environment():

    required = (
        "DATABASE_URL",
        "OPENWEATHER_API_KEY"
    )

    for key in required:

        if not os.environ.get(
            key,
            ""
        ).strip():

            raise RuntimeError(
                f"Missing required configuration: {key}"
            )

    os.environ.update({

        "AIRSENSE_CLOUD_MODE": "on",

        "DATA_MODE": "live",

        "AUTO_TRAIN_DEMO": "false",

        "OMP_NUM_THREADS": "1",

        "OPENBLAS_NUM_THREADS": "1",

        "MKL_NUM_THREADS": "1",

        "NUMEXPR_NUM_THREADS": "1"
    })

    os.environ.pop(
        "MODEL_PATH",
        None
    )


# ==================================================
# 4. SECURE CREDENTIAL INPUT
# ==================================================

def load_credentials():

    if not os.environ.get(
        "DATABASE_URL",
        ""
    ).strip():

        if not sys.stdin.isatty():

            raise RuntimeError(
                "DATABASE_URL is not configured"
            )

        os.environ["DATABASE_URL"] = (
            getpass.getpass(
                "Direct Neon connection URL: "
            )
        )

    if not os.environ.get(
        "OPENWEATHER_API_KEY",
        ""
    ).strip():

        if not sys.stdin.isatty():

            raise RuntimeError(
                "OPENWEATHER_API_KEY is not configured"
            )

        os.environ["OPENWEATHER_API_KEY"] = (
            getpass.getpass(
                "OpenWeather API key: "
            )
        )


# ==================================================
# 5. DATABASE SCHEMA VALIDATION
# ==================================================

def validate_tables(available):

    missing = REQUIRED_TABLES - set(
        available
    )

    if missing:

        raise RuntimeError(

            "Required database tables missing: "

            + ", ".join(
                sorted(missing)
            )
        )


def validate_database(db):

    from sqlalchemy import inspect

    if not db.CLOUD_MODE:

        raise RuntimeError(
            "Cloud database mode is required"
        )

    if db.DATABASE_BACKEND != "postgresql":

        raise RuntimeError(
            "PostgreSQL is required"
        )

    available = inspect(
        db.engine
    ).get_table_names(
        schema="public"
    )

    validate_tables(available)

    print("Database backend: PostgreSQL")

    print("Required database tables: OK")


# ==================================================
# 6. TRAINED MODEL VALIDATION
# ==================================================

def validate_model_bundle(bundle):

    if not isinstance(bundle, dict):

        raise RuntimeError(
            "Invalid trained model bundle"
        )

    required = {

        "model",

        "features",

        "blend_weight",

        "report"
    }

    if not required.issubset(bundle):

        raise RuntimeError(
            "Incomplete trained model bundle"
        )

    feature_count = len(
        bundle["features"]
    )

    if feature_count != 75:

        raise RuntimeError(
            "Unexpected trained feature count"
        )

    if (
        bundle["report"].get(
            "beats_persistence"
        ) is not True
    ):

        raise RuntimeError(
            "Model persistence benchmark failed"
        )

    return feature_count


# ==================================================
# 7. DATABASE RECORD COUNTS
# ==================================================

def database_counts(db):

    from sqlalchemy import text

    statement = text(
        """
        SELECT
            'predictions' AS table_name,
            COUNT(*) AS records
        FROM public.predictions

        UNION ALL

        SELECT
            'temporal_forecasts',
            COUNT(*)
        FROM public.temporal_forecasts

        UNION ALL

        SELECT
            'monitoring_logs',
            COUNT(*)
        FROM public.monitoring_logs

        UNION ALL

        SELECT
            'worker_heartbeat',
            COUNT(*)
        FROM public.worker_heartbeat
        """
    )

    with db.engine.connect() as connection:

        rows = connection.execute(
            statement
        ).all()

    return {

        table: int(count)

        for table, count in rows
    }


def print_counts(label, counts):

    print()

    print(label)

    for table, count in counts.items():

        print(
            f"  {table}: {count}"
        )


# ==================================================
# 8. SINGLE MONITORING CYCLE
# ==================================================

def execute_cycle(
    db,
    run_cycle,
    write_heartbeat,
    run_worker,
    security_store
):

    started = time.perf_counter()

    print()

    print("Starting one-shot monitoring worker")

    print(
        "Started at:",
        utcnow()
    )

    # Reuse the original worker runtime, including
    # its existing PostgreSQL concurrency control.
    #
    # The final True argument selects once mode.

    result = run_worker(

        db,

        run_cycle,

        write_heartbeat,

        True
    )

    elapsed = (
        time.perf_counter() - started
    )

    print(
        "Worker return value:",
        result
    )

    print(
        "Worker elapsed seconds:",
        round(elapsed, 3)
    )

    if type(result) is not int or result != 0:

        raise RuntimeError(
            "Monitoring worker did not return "
            "a confirmed successful exit code"
        )

    # Remove only expired authentication records.

    cleanup = security_store.cleanup()

    print()

    print(
        "Expired sessions removed:",
        cleanup["expired_sessions"]
    )

    print(
        "Expired rate-limit buckets removed:",
        cleanup["expired_rate_limits"]
    )

    return {

        "exit_code": result,

        "elapsed_seconds": round(
            elapsed,
            3
        ),

        "cleanup": cleanup
    }


# ==================================================
# 9. EXECUTION ENTRY POINT
# ==================================================

def main(argv=None):

    parser = argparse.ArgumentParser(

        description=(
            "AirSense one-shot cloud monitoring"
        )
    )

    parser.add_argument(

        "--execute",

        action="store_true",

        help=(
            "Execute one monitoring cycle and "
            "clean expired security records"
        )
    )

    args = parser.parse_args(argv)

    logging.basicConfig(

        level=logging.INFO,

        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s: %(message)s"
        )
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    db = None

    try:

        print("=" * 60)

        print(
            "AIRSENSE CLOUD MONITORING"
        )

        print(
            "Version:",
            VERSION
        )

        print(
            "Mode:",
            (
                "EXECUTE"
                if args.execute
                else "READ-ONLY PREFLIGHT"
            )
        )

        print("=" * 60)

        load_credentials()

        configure_environment()

        # Import database and ML modules only after
        # all cloud environment settings are ready.

        from . import database as db

        from .temporal import (
            load_temporal_model
        )

        from .forecast_store import (
            model_version
        )

        from .security_store import (
            PostgreSQLSecurityStore
        )

        # ------------------------------------------
        # Verify cloud database
        # ------------------------------------------

        validate_database(db)

        security_store = (
            PostgreSQLSecurityStore(
                db.engine
            )
        )

        security_health = (
            security_store.health()
        )

        if security_health.get("status") != "ok":

            raise RuntimeError(
                "Security storage is unavailable"
            )

        print(
            "Persistent security storage: OK"
        )

        # ------------------------------------------
        # Verify trained model
        # ------------------------------------------

        model_started = time.perf_counter()

        bundle = load_temporal_model()

        features = validate_model_bundle(
            bundle
        )

        model_version()

        model_elapsed = (
            time.perf_counter()
            - model_started
        )

        print(
            "Model features:",
            features
        )

        print(
            "Persistence benchmark: PASSED"
        )

        print(
            "Model initialization seconds:",
            round(model_elapsed, 3)
        )

        # ------------------------------------------
        # Read current cloud database counts
        # ------------------------------------------

        before = database_counts(db)

        print_counts(
            "Current cloud records:",
            before
        )

        # ------------------------------------------
        # Read-only mode is the default
        # ------------------------------------------

        if not args.execute:

            print()

            print(
                "Cloud monitoring preflight passed."
            )

            print(
                "No monitoring cycle was executed."
            )

            print(
                "No authentication cleanup was executed."
            )

            return 0

        # ------------------------------------------
        # Require explicit execution confirmation
        # ------------------------------------------

        if not sys.stdin.isatty():

            raise RuntimeError(
                "Manual execution requires an "
                "interactive terminal"
            )

        print()

        print(
            "WARNING: This operation can write "
            "forecasts and monitoring records "
            "to Neon."
        )

        print(
            "Ensure database reconciliation is "
            "complete and the local worker is stopped."
        )

        confirmation = input(

            "Type RUN to execute one cycle: "

        ).strip()

        if confirmation != "RUN":

            print("Execution cancelled.")

            return 1

        # ------------------------------------------
        # Reuse existing AirSense monitoring modules
        # ------------------------------------------

        from .monitoring import (
            run_cycle
        )

        from .operations import (
            write_heartbeat
        )

        from .worker_runtime import (
            run_worker
        )

        execution = execute_cycle(

            db,

            run_cycle,

            write_heartbeat,

            run_worker,

            security_store
        )

        after = database_counts(db)

        print_counts(
            "Cloud records after execution:",
            after
        )

        print()

        print("Record changes:")

        for table in before:

            change = (

                after.get(table, 0)

                - before[table]
            )

            print(
                f"  {table}: {change:+d}"
            )

        print()

        print(
            "Worker elapsed seconds:",
            execution["elapsed_seconds"]
        )

        print(
            "One-shot worker invocation finished."
        )

        print(
            "Inspect monitoring records to verify "
            "individual city outcomes."
        )

        return 0

    except KeyboardInterrupt:

        print(
            "\nMonitoring execution interrupted.",
            file=sys.stderr
        )

        return 130

    except Exception as exc:

        # Avoid deliberately logging raw database
        # connection details or secret values.

        logger.error(

            "Cloud monitoring failed: %s",

            type(exc).__name__
        )

        return 1

    finally:

        if db is not None:

            db.engine.dispose()


# ==================================================
# 10. COMMAND LINE ENTRY POINT
# ==================================================

if __name__ == "__main__":

    raise SystemExit(main())