
import math
import threading

from contextlib import contextmanager

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException

from sqlalchemy import (
    DateTime,
    Integer,
    JSON,
    select,
    text
)

from sqlalchemy.orm import (
    Mapped,
    Session,
    mapped_column
)

from . import database as db

from . import forecast_store as store

from .model import CITIES

from .temporal import (
    resolve_city,
    temporal_forecast
)


# ==================================================
# 1. OPERATIONAL CONFIGURATION
# ==================================================

router = APIRouter(

    prefix="/api/ops",

    tags=["Operations"]
)

CACHE_SECONDS = 120

MAX_INPUT_AGE_HOURS = 6

HEARTBEAT_MAX_AGE = 300

CITY_LOCK_BASE = 730100

CITY_LOCKS = {

    city: threading.Lock()

    for city in CITIES
}


def utcnow():

    return datetime.now(timezone.utc)


def to_utc(value):

    if isinstance(value, str):

        value = datetime.fromisoformat(

            value.replace("Z", "+00:00")
        )

    if value.tzinfo is None:

        value = value.replace(
            tzinfo=timezone.utc
        )

    return value.astimezone(
        timezone.utc
    )


# ==================================================
# 2. WORKER HEARTBEAT TABLE
# ==================================================

class WorkerHeartbeat(db.Base):

    __tablename__ = "worker_heartbeat"

    id: Mapped[int] = mapped_column(

        Integer,

        primary_key=True
    )

    updated_at: Mapped[datetime] = mapped_column(

        DateTime(timezone=True),

        nullable=False
    )

    payload: Mapped[dict] = mapped_column(

        JSON,

        nullable=False
    )


# ==================================================
# 3. VALIDATE A CACHED FORECAST
# ==================================================

def cache_eligible(record, now, *, scheduled_read=False):

    try:

        observed = to_utc(
            record.observed_at
        )

        created = to_utc(
            record.created_at
        )

        target = to_utc(
            record.payload["target_at"]
        )

        predicted = float(

            record.payload["predicted_aqi"]
        )

        current = float(

            record.payload["current_aqi"]
        )

    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError
    ):

        return False

    latest_completed = (

        now.replace(

            minute=0,

            second=0,

            microsecond=0
        )

        - timedelta(hours=1)
    )

    input_age = (

        now - observed

    ).total_seconds() / 3600

    creation_age = (

        now - created

    ).total_seconds()

    if not (

        math.isfinite(predicted)

        and math.isfinite(current)

        and 0 <= predicted <= 500

        and 0 <= current <= 500

        and 0 <= input_age <= MAX_INPUT_AGE_HOURS

        and creation_age >= 0

        and created >= observed

        and observed <= latest_completed

        and target - observed == timedelta(hours=24)

        and target > now
    ):

        return False

    # Public scheduled reads may serve any still-valid input within the
    # six-hour bound. Keep the stricter generation cache below unchanged.
    if scheduled_read:
        return True

    # Reuse a forecast for the newest completed
    # hour, or a recently created valid forecast.

    return (

        observed == latest_completed

        or creation_age <= CACHE_SECONDS
    )


# ==================================================
# 4. READ EXISTING FORECAST CACHE
# ==================================================

def cached_forecast(city, version, now, *, scheduled_read=False):

    with Session(db.engine) as session:

        record = session.scalar(

            select(store.TemporalRecord)

            .where(

                store.TemporalRecord.city == city,

                store.TemporalRecord.model_version
                == version
            )

            .order_by(

                store.TemporalRecord.observed_at.desc(),

                store.TemporalRecord.id.desc()
            )

            .limit(1)
        )

        if record is None:

            return None

        if not cache_eligible(record, now, scheduled_read=scheduled_read):

            return None

        result = store.serialize(

            record,

            reused=True
        )

        result["cache_hit"] = True

        return result


# ==================================================
# 5. PER-CITY CONCURRENCY CONTROL
# ==================================================

@contextmanager
def city_lock(city):

    local_lock = CITY_LOCKS[city]

    if not local_lock.acquire(
        blocking=False
    ):

        raise HTTPException(

            409,

            "Forecast already in progress. "
            "Refresh shortly."
        )

    try:

        if db.engine.dialect.name == "postgresql":

            lock_id = (

                CITY_LOCK_BASE

                + sorted(CITIES).index(city)
            )

            # Transaction-scoped advisory lock.
            # Released automatically on commit
            # or rollback.

            with db.engine.begin() as connection:

                acquired = connection.execute(

                    text(

                        "SELECT "
                        "pg_try_advisory_xact_lock(:key)"
                    ),

                    {"key": lock_id}

                ).scalar_one()

                if not acquired:

                    raise HTTPException(

                        409,

                        "Another process is forecasting "
                        "this city. Refresh shortly."
                    )

                yield

        else:

            # SQLite compatibility for local tests.

            yield

    finally:

        local_lock.release()


# ==================================================
# 6. CENTRALIZED FORECAST SERVICE
# ==================================================

def get_or_generate(
    city,
    forecast_fn=None
):

    city = resolve_city(city)

    if forecast_fn is None:

        forecast_fn = temporal_forecast

    version = store.model_version()

    # Fast path: no provider calls or inference.

    cached = cached_forecast(

        city,

        version,

        utcnow()
    )

    if cached is not None:

        return cached

    # Prevent concurrent expensive operations
    # for the same city.

    with city_lock(city):

        # Another request may have saved a valid
        # forecast before we acquired the lock.

        cached = cached_forecast(

            city,

            version,

            utcnow()
        )

        if cached is not None:

            return cached

        result = store.save_forecast(

            forecast_fn(city)
        )

        result["cache_hit"] = False

        return result


# ==================================================
# 7. SAVE WORKER HEARTBEAT
# ==================================================

def write_heartbeat(payload):

    with Session(db.engine) as session:

        session.merge(

            WorkerHeartbeat(

                id=1,

                updated_at=utcnow(),

                payload=dict(payload)
            )
        )

        session.commit()


# ==================================================
# 8. WORKER HEALTH API
# ==================================================

@router.get("/worker")
def worker_status():

    now = utcnow()

    with Session(db.engine) as session:

        row = session.get(

            WorkerHeartbeat,

            1
        )

        if row is None:

            return {

                "state": "not_started",

                "fresh": False,

                "heartbeat_age_seconds": None,

                "updated_at": None
            }

        updated = to_utc(
            row.updated_at
        )

        age = (

            now - updated

        ).total_seconds()

        payload = dict(
            row.payload
        )

        reported_state = payload.get(

            "state",

            "unknown"
        )

        fresh = (

            0 <= age <= HEARTBEAT_MAX_AGE

            and reported_state in {
                "running",
                "idle"
            }
        )

        if reported_state == "stopped":

            state = "stopped"

        elif not fresh:

            state = "stale"

        else:

            state = reported_state

        return {

            **payload,

            "state": state,

            "reported_state": reported_state,

            "fresh": fresh,

            "updated_at": updated.isoformat(),

            "heartbeat_age_seconds": round(
                age,
                2
            )
        }