"""Single-city scheduled AirSense monitoring."""

import inspect
import logging

from sqlalchemy import text


VERSION = "13.8.3"

CITIES = {

    "hyderabad": "Hyderabad",

    "delhi": "Delhi",

    "mumbai": "Mumbai",

    "bengaluru": "Bengaluru",

    "chennai": "Chennai",

    "kolkata": "Kolkata"
}

# Separate PostgreSQL advisory lock namespace
# for scheduled monitoring jobs.

LOCK_NAMESPACE = 138300

LOCK_RESOURCE = 1

logger = logging.getLogger(
    "airsense.scheduled_monitor"
)


# ==================================================
# 1. CLOUD DATABASE VALIDATION
# ==================================================

def require_cloud_database(db):

    if not db.CLOUD_MODE:

        raise RuntimeError(
            "Cloud database mode required"
        )

    if db.DATABASE_BACKEND != "postgresql":

        raise RuntimeError(
            "PostgreSQL required"
        )


# ==================================================
# 2. FORECAST OPERATION VALIDATION
# ==================================================

def validate_operation(operation):

    # Confirm that the existing forecasting
    # operation can be called with one city.

    inspect.signature(
        operation
    ).bind("Hyderabad")


# ==================================================
# 3. EXTRACT FORECAST IDENTITY
# ==================================================

def forecast_identity(result):

    if not isinstance(result, dict):

        raise RuntimeError(
            "Invalid forecasting operation result"
        )

    if type(result.get("reused")) is not bool:

        raise RuntimeError(
            "Forecast reuse status missing"
        )

    candidates = [result]

    for key in (
        "forecast",
        "record",
        "payload"
    ):

        item = result.get(key)

        if isinstance(item, dict):

            candidates.append(item)

    ids = set()

    observed_values = set()

    for item in candidates:

        for field in (
            "forecast_id",
            "record_id",
            "id"
        ):

            value = item.get(field)

            if type(value) is int and value > 0:

                ids.add(value)

        observed = item.get(
            "observed_at"
        )

        if isinstance(observed, str) and observed:

            observed_values.add(observed)

    if len(ids) > 1:

        raise RuntimeError(
            "Ambiguous forecast identity"
        )

    if len(observed_values) > 1:

        raise RuntimeError(
            "Ambiguous forecast observation time"
        )

    record_id = next(
        iter(ids),
        None
    )

    observed_at = next(
        iter(observed_values),
        None
    )

    if record_id is None and observed_at is None:

        raise RuntimeError(
            "Forecast identity missing"
        )

    return {

        "record_id": record_id,

        "observed_at": observed_at,

        "outcome": (
            "reused"
            if result["reused"]
            else "saved"
        )
    }


# ==================================================
# 4. VERIFY THE SAVED FORECAST
# ==================================================

def resolve_forecast(
    connection,
    city,
    version,
    identity
):

    statement = """
        SELECT id
        FROM public.temporal_forecasts
        WHERE city = :city
          AND model_version = :version
    """

    parameters = {

        "city": city,

        "version": version
    }

    if identity["record_id"] is not None:

        statement += " AND id = :record_id"

        parameters["record_id"] = (
            identity["record_id"]
        )

    if identity["observed_at"] is not None:

        statement += " AND observed_at = :observed_at"

        parameters["observed_at"] = (
            identity["observed_at"]
        )

    rows = connection.execute(

        text(statement),

        parameters

    ).scalars().all()

    if len(rows) != 1:

        raise RuntimeError(
            "Unable to verify exact saved forecast"
        )

    return int(rows[0])


# ==================================================
# 5. SCHEDULER PREFLIGHT
# ==================================================

def check_scheduler():

    from . import database as db

    from .operations import (
        get_or_generate
    )

    require_cloud_database(db)

    validate_operation(
        get_or_generate
    )

    with db.engine.connect() as connection:

        connection.execute(
            text(
                """
                SELECT
                    slot_utc,
                    city,
                    forecast_id,
                    monitoring_log_id,
                    outcome,
                    completed_at
                FROM public.scheduled_monitoring_runs
                LIMIT 0
                """
            )
        )

    return {

        "status": "ready",

        "scheduler_version": VERSION,

        "database": "postgresql",

        "supported_cities": list(
            CITIES.values()
        ),

        "execution_mode": "single_city"
    }


# ==================================================
# 6. EXPIRED SECURITY RECORD CLEANUP
# ==================================================

def cleanup_expired(connection):

    sessions = connection.execute(
        text(
            """
            DELETE FROM public.auth_sessions
            WHERE expires_at <= CURRENT_TIMESTAMP
            """
        )
    )

    limits = connection.execute(
        text(
            """
            DELETE FROM public.auth_rate_limits
            WHERE expires_at <= CURRENT_TIMESTAMP
            """
        )
    )

    return {

        "expired_sessions": sessions.rowcount,

        "expired_rate_limits": limits.rowcount
    }


# ==================================================
# 7. WRITE A MONITORING LOG
# ==================================================

def write_monitoring_log(
    connection,
    city,
    started_at,
    outcome,
    forecast_id
):

    messages = {

        "saved": "Scheduled forecast saved",

        "reused": "Scheduled forecast reused",

        "error": "Scheduled forecast failed"
    }

    record_id = connection.execute(

        text(
            """
            INSERT INTO public.monitoring_logs (
                city,
                started_at,
                finished_at,
                status,
                message,
                forecast_id
            )
            VALUES (
                :city,
                :started_at,
                clock_timestamp(),
                :status,
                :message,
                :forecast_id
            )
            RETURNING id
            """
        ),

        {

            "city": city,

            "started_at": started_at,

            "status": outcome,

            "message": messages[outcome],

            "forecast_id": forecast_id
        }

    ).scalar_one()

    return int(record_id)


# ==================================================
# 8. EXECUTE ONE SCHEDULED CITY
# ==================================================

def run_scheduled_city(city_slug):

    if city_slug not in CITIES:

        raise ValueError(
            "Unsupported scheduled city"
        )

    city = CITIES[city_slug]

    from . import database as db

    from .operations import (
        get_or_generate
    )

    from .forecast_store import (
        model_version
    )

    require_cloud_database(db)

    validate_operation(
        get_or_generate
    )

    version = model_version()

    with db.engine.begin() as connection:

        connection.execute(
            text(
                "SET LOCAL lock_timeout = '3s'"
            )
        )

        connection.execute(
            text(
                "SET LOCAL statement_timeout = '10s'"
            )
        )

        # ------------------------------------------
        # Prevent simultaneous scheduled jobs
        # ------------------------------------------

        acquired = connection.execute(

            text(
                """
                SELECT pg_try_advisory_xact_lock(
                    :namespace,
                    :resource
                )
                """
            ),

            {

                "namespace": LOCK_NAMESPACE,

                "resource": LOCK_RESOURCE
            }

        ).scalar_one()

        if not acquired:

            return {

                "status": "busy",

                "city": city
            }

        # ------------------------------------------
        # Determine the current hourly slot
        # ------------------------------------------

        slot, started_at = connection.execute(

            text(
                """
                SELECT
                    date_trunc(
                        'hour',
                        clock_timestamp(),
                        'UTC'
                    ),
                    clock_timestamp()
                """
            )

        ).one()

        # ------------------------------------------
        # Check whether this job already succeeded
        # ------------------------------------------

        existing = connection.execute(

            text(
                """
                SELECT
                    forecast_id,
                    monitoring_log_id,
                    outcome
                FROM public.scheduled_monitoring_runs
                WHERE slot_utc = :slot
                  AND city = :city
                """
            ),

            {

                "slot": slot,

                "city": city
            }

        ).mappings().one_or_none()

        if existing is not None:

            return {

                "status": "already_completed",

                "city": city,

                "slot_utc": slot.isoformat(),

                "forecast_id": int(
                    existing["forecast_id"]
                ),

                "outcome": existing["outcome"]
            }

        # ------------------------------------------
        # Reuse the existing forecasting operation
        # ------------------------------------------

        try:

            result = get_or_generate(city)

            identity = forecast_identity(
                result
            )

            forecast_id = resolve_forecast(

                connection,

                city,

                version,

                identity
            )

        except Exception as exc:

            logger.error(

                "Scheduled forecast failed; city=%s; type=%s",

                city,

                type(exc).__name__
            )

            write_monitoring_log(

                connection,

                city,

                started_at,

                "error",

                None
            )

            return {

                "status": "error",

                "city": city
            }

        outcome = identity["outcome"]

        # ------------------------------------------
        # Save monitoring result
        # ------------------------------------------

        monitoring_log_id = write_monitoring_log(

            connection,

            city,

            started_at,

            outcome,

            forecast_id
        )

        # ------------------------------------------
        # Save successful hourly execution
        # ------------------------------------------

        connection.execute(

            text(
                """
                INSERT INTO public.scheduled_monitoring_runs (
                    slot_utc,
                    city,
                    forecast_id,
                    monitoring_log_id,
                    outcome,
                    completed_at
                )
                VALUES (
                    :slot,
                    :city,
                    :forecast_id,
                    :monitoring_log_id,
                    :outcome,
                    clock_timestamp()
                )
                """
            ),

            {

                "slot": slot,

                "city": city,

                "forecast_id": forecast_id,

                "monitoring_log_id": monitoring_log_id,

                "outcome": outcome
            }
        )

        # ------------------------------------------
        # Clean expired authentication records
        # ------------------------------------------

        cleanup = cleanup_expired(
            connection
        )

        logger.info(

            "Scheduled forecast completed; city=%s; outcome=%s",

            city,

            outcome
        )

        return {

            "status": "completed",

            "city": city,

            "slot_utc": slot.isoformat(),

            "forecast_id": forecast_id,

            "monitoring_log_id": monitoring_log_id,

            "outcome": outcome,

            "cleanup": cleanup
        }