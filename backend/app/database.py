import os

from datetime import datetime, timezone

from sqlalchemy import (
    create_engine,
    String,
    Float,
    DateTime,
    JSON,
    Integer,
    select
)

from sqlalchemy.engine import make_url

from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    Session
)

from .cloud_database import (
    cloud_mode_enabled,
    normalize_cloud_url,
    create_cloud_engine
)


# ==================================================
# 1. DATABASE CONFIGURATION
# ==================================================

CLOUD_MODE = cloud_mode_enabled()

RAW_DATABASE_URL = os.getenv(
    "DATABASE_URL",
    ""
).strip()


if CLOUD_MODE:

    database_url = normalize_cloud_url(
        RAW_DATABASE_URL
    )

    DATABASE_URL = database_url.render_as_string(
        hide_password=False
    )

else:

    DATABASE_URL = (

        RAW_DATABASE_URL

        or "sqlite:///./aqi.db"
    )

    database_url = make_url(DATABASE_URL)


DATABASE_BACKEND = (
    database_url.get_backend_name()
)


# ==================================================
# 2. DATABASE CONNECTION ENGINE
# ==================================================

if CLOUD_MODE:

    engine = create_cloud_engine(
        RAW_DATABASE_URL
    )


elif DATABASE_BACKEND == "sqlite":

    engine = create_engine(

        database_url,

        pool_pre_ping=True,

        hide_parameters=True,

        connect_args={

            "check_same_thread": False
        }
    )


elif DATABASE_BACKEND == "postgresql":

    engine = create_engine(

        database_url,

        pool_pre_ping=True,

        pool_size=5,

        max_overflow=10,

        pool_timeout=30,

        pool_recycle=1800,

        hide_parameters=True,

        connect_args={

            "connect_timeout": 10
        }
    )


else:

    raise RuntimeError(

        f"Unsupported database backend: "
        f"{DATABASE_BACKEND}"
    )


# ==================================================
# 3. SQLALCHEMY DECLARATIVE BASE
# ==================================================

class Base(DeclarativeBase):

    pass


# ==================================================
# 4. ORIGINAL PREDICTION TABLE
# ==================================================

class Prediction(Base):

    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(

        Integer,

        primary_key=True
    )

    city: Mapped[str] = mapped_column(

        String(150),

        index=True
    )

    created_at: Mapped[datetime] = mapped_column(

        DateTime(timezone=True),

        index=True,

        default=lambda: datetime.now(
            timezone.utc
        )
    )

    target_at: Mapped[datetime] = mapped_column(

        DateTime(timezone=True)
    )

    aqi: Mapped[float] = mapped_column(

        Float
    )

    category: Mapped[str] = mapped_column(

        String(30)
    )

    source: Mapped[str] = mapped_column(

        String(30)
    )

    model_source: Mapped[str] = mapped_column(

        String(30)
    )

    measurements: Mapped[dict] = mapped_column(

        JSON
    )


# ==================================================
# 5. TIMEZONE NORMALIZATION
# ==================================================

def iso(dt):

    if dt.tzinfo is None:

        dt = dt.replace(
            tzinfo=timezone.utc
        )

    return dt.astimezone(

        timezone.utc

    ).isoformat()


# ==================================================
# 6. SERIALIZE PREDICTION RECORD
# ==================================================

def serialize(record):

    return {

        "id": record.id,

        "city": record.city,

        "created_at": iso(
            record.created_at
        ),

        "target_at": iso(
            record.target_at
        ),

        "aqi": record.aqi,

        "category": record.category,

        "source": record.source,

        "model_source": record.model_source,

        "measurements": record.measurements
    }


# ==================================================
# 7. SAVE ORIGINAL PREDICTION
# ==================================================

def save(record):

    with Session(engine) as session:

        prediction = Prediction(
            **record
        )

        session.add(prediction)

        try:

            session.commit()

            session.refresh(prediction)

            return serialize(prediction)

        except Exception:

            session.rollback()

            raise


# ==================================================
# 8. RETRIEVE ORIGINAL PREDICTION HISTORY
# ==================================================

def history(city=None, limit=50):

    with Session(engine) as session:

        query = select(Prediction)

        if city:

            query = query.where(

                Prediction.city == city
            )

        query = query.order_by(

            Prediction.created_at.desc(),

            Prediction.id.desc()

        ).limit(limit)

        records = session.scalars(
            query
        ).all()

        return [

            serialize(record)

            for record in reversed(records)
        ]


# ==================================================
# 9. DATABASE CONNECTION INFORMATION
# ==================================================

def database_info():

    return {

        "backend": DATABASE_BACKEND,

        "database": engine.url.database,

        "host": engine.url.host,

        "port": engine.url.port
    }