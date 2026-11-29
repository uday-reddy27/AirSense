
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256

from sqlalchemy import (
    DateTime,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    select
)

from sqlalchemy.exc import IntegrityError

from sqlalchemy.orm import (
    Mapped,
    mapped_column,
    Session
)

from . import database as db
from .temporal import MODEL_FILE


# ==================================================
# 1. TEMPORAL FORECAST DATABASE TABLE
# ==================================================

class TemporalRecord(db.Base):

    __tablename__ = "temporal_forecasts"

    __table_args__ = (

        UniqueConstraint(

            "city",

            "observed_at",

            "model_version",

            name="uq_temporal_city_hour_model"
        ),
    )

    id: Mapped[int] = mapped_column(

        Integer,

        primary_key=True
    )

    city: Mapped[str] = mapped_column(

        String(100),

        index=True
    )

    observed_at: Mapped[str] = mapped_column(

        String(40),

        index=True
    )

    model_version: Mapped[str] = mapped_column(

        String(64)
    )

    created_at: Mapped[datetime] = mapped_column(

        DateTime(timezone=True)
    )

    payload: Mapped[dict] = mapped_column(

        JSON
    )


# ==================================================
# 2. IDENTIFY THE TRAINED MODEL VERSION
# ==================================================

@lru_cache(maxsize=1)
def model_version():

    with MODEL_FILE.open("rb") as file:

        return sha256(
            file.read()
        ).hexdigest()


# ==================================================
# 3. SERIALIZE DATABASE RECORD
# ==================================================

def serialize(record, reused=None):

    data = {

        **record.payload,

        "id": record.id,

        "created_at": db.iso(
            record.created_at
        ),

        "model_version": record.model_version
    }

    if reused is not None:

        data["reused"] = reused

    return data


# ==================================================
# 4. SAVE TEMPORAL FORECAST
# ==================================================

def save_forecast(result):

    observed = datetime.fromisoformat(

        result["observed_at"]
    )

    if observed.tzinfo is None:

        raise ValueError(

            "Forecast observation must have a timezone"
        )

    # Normalize observation time to UTC
    observed = observed.astimezone(

        timezone.utc

    ).isoformat()

    version = model_version()

    # Identify an existing forecast for the same
    # city, observation hour and model version.
    query = select(TemporalRecord).where(

        TemporalRecord.city == result["city"],

        TemporalRecord.observed_at == observed,

        TemporalRecord.model_version == version
    )

    with Session(db.engine) as session:

        existing = session.scalar(query)

        if existing is not None:

            return serialize(

                existing,

                reused=True
            )

        record = TemporalRecord(

            city=result["city"],

            observed_at=observed,

            model_version=version,

            created_at=datetime.now(
                timezone.utc
            ),

            payload={

                **result,

                "observed_at": observed
            }
        )

        session.add(record)

        try:

            session.commit()

        except IntegrityError:

            # Protect against simultaneous requests
            # attempting to insert the same forecast.
            session.rollback()

            existing = session.scalar(query)

            if existing is None:

                raise

            return serialize(

                existing,

                reused=True
            )

        session.refresh(record)

        return serialize(

            record,

            reused=False
        )


# ==================================================
# 5. RETRIEVE SAVED TEMPORAL FORECASTS
# ==================================================

def forecast_history(city=None, limit=50):

    with Session(db.engine) as session:

        query = select(TemporalRecord)

        if city:

            query = query.where(

                TemporalRecord.city == city
            )

        records = session.scalars(

            query.order_by(

                TemporalRecord.observed_at.desc(),

                TemporalRecord.id.desc()

            ).limit(limit)

        ).all()

        return [

            serialize(record)

            for record in records
        ]