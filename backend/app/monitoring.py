
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    select
)

from sqlalchemy.orm import (
    Mapped,
    Session,
    mapped_column
)

from . import database as db

from .forecast_store import (
    TemporalRecord,
    save_forecast
)

from .model import CITIES
from .temporal import temporal_forecast
from .operations import get_or_generate


# ==================================================
# 1. MONITORING CONFIGURATION
# ==================================================

router = APIRouter(
    tags=["Automatic monitoring"]
)

ALERT_THRESHOLD = 201


def utcnow():
    return datetime.now(timezone.utc)


# ==================================================
# 2. MONITORING DATABASE TABLE
# ==================================================

class MonitoringLog(db.Base):

    __tablename__ = "monitoring_logs"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True
    )

    city: Mapped[str] = mapped_column(
        String(100),
        index=True
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )

    finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True
    )

    status: Mapped[str] = mapped_column(
        String(20)
    )

    message: Mapped[str] = mapped_column(
        String(200)
    )

    forecast_id: Mapped[int | None] = mapped_column(
        ForeignKey("temporal_forecasts.id"),
        nullable=True
    )


# ==================================================
# 3. STORE MONITORING EXECUTION LOG
# ==================================================

def log_attempt(
    city,
    started,
    status,
    message,
    forecast_id=None
):

    with Session(db.engine) as session:

        session.add(
            MonitoringLog(
                city=city,
                started_at=started,
                finished_at=utcnow(),
                status=status,
                message=message,
                forecast_id=forecast_id
            )
        )

        session.commit()


# ==================================================
# 4. EXECUTE SIX-CITY MONITORING CYCLE
# ==================================================

def run_cycle(progress=None):

    counts = {
        "saved": 0,
        "reused": 0,
        "error": 0
    }

    for city in CITIES:

        if progress is not None:

            progress(city)

        started = utcnow()
        forecast_id = None

        try:

            # Generate the advanced forecast.
            result = get_or_generate(
                city,
                forecast_fn=temporal_forecast
            )

            forecast_id = result["id"]

            status = (
                "reused"
                if result["reused"]
                else "saved"
            )

            message = (
                "Existing forecast reused"
                if result["reused"]
                else "New forecast saved"
            )

        except HTTPException as exc:

            status = "error"

            message = (
                "Forecast unavailable "
                f"(HTTP {exc.status_code})"
            )

        except Exception as exc:

            status = "error"

            message = (
                "Forecast failed "
                f"({type(exc).__name__})"
            )

        # Store sanitized execution details.
        # Never include credentials or provider URLs.

        log_attempt(
            city,
            started,
            status,
            message,
            forecast_id
        )

        counts[status] += 1

        print(
            f"{city}: {message}",
            flush=True
        )

    return counts


# ==================================================
# 5. SERIALIZE MONITORING RECORD
# ==================================================

def serialize_log(row):
    from .security import public_access_setting
    message = row.message
    if public_access_setting():
        message = {"saved": "New forecast saved", "reused": "Existing forecast reused",
                   "error": "Forecast unavailable"}.get(row.status, "Monitoring update")

    return {
        "id": row.id,
        "city": row.city,
        "started_at": db.iso(row.started_at),
        "finished_at": db.iso(row.finished_at),
        "status": row.status,
        "message": message,
        "forecast_id": row.forecast_id
    }


# ==================================================
# 6. MONITORING STATUS API
# ==================================================

@router.get("/api/monitoring/status")
def monitoring_status():

    latest = []

    with Session(db.engine) as session:

        for city in CITIES:

            row = session.scalar(
                select(MonitoringLog)
                .where(
                    MonitoringLog.city == city
                )
                .order_by(
                    MonitoringLog.finished_at.desc(),
                    MonitoringLog.id.desc()
                )
                .limit(1)
            )

            latest.append(
                serialize_log(row)
                if row
                else {
                    "city": city,
                    "status": "not_checked"
                }
            )

    return {
        "checked_at": db.iso(utcnow()),
        "alert_threshold": ALERT_THRESHOLD,
        "schedule": (
            "Hourly at minute 10 UTC; "
            "initial run on worker startup"
        ),
        "cities": latest
    }


# ==================================================
# 7. MONITORING HISTORY API
# ==================================================

@router.get("/api/monitoring/logs")
def monitoring_logs(
    limit: int = Query(50, ge=1, le=200)
):

    with Session(db.engine) as session:

        rows = session.scalars(
            select(MonitoringLog)
            .order_by(
                MonitoringLog.finished_at.desc(),
                MonitoringLog.id.desc()
            )
            .limit(limit)
        ).all()

        return {
            "items": [
                serialize_log(row)
                for row in rows
            ]
        }


# ==================================================
# 8. FORECAST ALERTS API
# ==================================================

@router.get("/api/monitoring/alerts")
def monitoring_alerts(
    limit: int = Query(50, ge=1, le=200)
):

    with Session(db.engine) as session:

        rows = session.scalars(
            select(TemporalRecord)
            .where(
                TemporalRecord.payload[
                    "predicted_aqi"
                ].as_integer() >= ALERT_THRESHOLD
            )
            .order_by(
                TemporalRecord.observed_at.desc(),
                TemporalRecord.id.desc()
            )
            .limit(limit)
        ).all()

        items = [

            {
                "forecast_id": row.id,

                "city": row.city,

                "predicted_aqi": (
                    row.payload["predicted_aqi"]
                ),

                "category": (
                    row.payload["category"]
                ),

                "observed_at": row.observed_at,

                "target_at": (
                    row.payload["target_at"]
                ),

                "created_at": db.iso(
                    row.created_at
                ),

                "model_version": row.model_version
            }

            for row in rows
        ]

    return {
        "threshold": ALERT_THRESHOLD,

        "items": items,

        "note": (
            "Historical forecast alerts, not "
            "measured AQI or official health advisories."
        )
    }


# ==================================================
# 9. MONITORING DASHBOARD ROUTE
# ==================================================

@router.get(
    "/monitoring",
    include_in_schema=False
)
def monitoring_page():

    return FileResponse(
        Path(__file__).with_name(
            "monitoring.html"
        ),
        media_type="text/html"
    )

# AIRSENSE_PHASE10_INSTALLED
