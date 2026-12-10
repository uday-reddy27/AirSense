
from contextlib import asynccontextmanager

from datetime import (
    datetime,
    timedelta,
    timezone
)

import os
import joblib
import numpy as np
import pandas as pd

from fastapi import (
    FastAPI,
    HTTPException,
    Query
)

from fastapi.middleware.cors import CORSMiddleware

from starlette.concurrency import run_in_threadpool

from sqlalchemy import text

from . import database as db

from .model import (
    MODEL_PATH,
    FEATURES,
    category,
    train,
    CITIES
)

from .schemas import ManualPrediction

from .weather import (
    get_observation,
    MODE
)

from .temporal import (
    router as temporal_router,
    temporal_forecast,
    resolve_city
)

from .forecast_store import (
    save_forecast,
    forecast_history, model_version
)

from .monitoring import (
    router as monitoring_router
)

from .analytics import router as analytics_router
from .cpcb_api import router as cpcb_router
from .nationwide_api import router as nationwide_router
from .openaq_api import router as openaq_router
from .satellite_api import router as satellite_router
from .firms_api import router as firms_router

from .operations import (
    router as operations_router,
    get_or_generate, cached_forecast, utcnow
)

from .security import install_security
from .provider_cache import provider_cache


# ==================================================
# 1. APPLICATION STARTUP AND SHUTDOWN
# ==================================================

@asynccontextmanager
async def lifespan(app):

    # Validate provider settings at startup.
    await run_in_threadpool(provider_cache().health)

    # Initialize all database tables.

    db.Base.metadata.create_all(
        db.engine
    )

    # Preserve the original manual model.

    if not MODEL_PATH.exists():

        if os.getenv(

            "AUTO_TRAIN_DEMO",
            "true"

        ).lower() != "true":

            raise RuntimeError(
                "Original model file is missing"
            )

        train()

    app.state.bundle = joblib.load(
        MODEL_PATH
    )

    # Validate original model schema.

    if (
        app.state.bundle["info"]["features"]
        != FEATURES
    ):

        raise RuntimeError(
            "Original model feature schema mismatch"
        )

    try:

        yield

    finally:

        db.engine.dispose()


# ==================================================
# 2. FASTAPI APPLICATION
# ==================================================

app = FastAPI(

    title="AirSense AQI API",

    version="1.1.0",

    lifespan=lifespan
)


# Register all application routers.

app.include_router(
    temporal_router
)

app.include_router(
    monitoring_router
)

app.include_router(analytics_router)
app.include_router(cpcb_router)
app.include_router(nationwide_router)
app.include_router(openaq_router)
app.include_router(satellite_router)
app.include_router(firms_router)


# ==================================================
# 3. CORS CONFIGURATION
# ==================================================

app.add_middleware(

    CORSMiddleware,

    allow_origins=os.getenv(

        "CORS_ORIGINS",

        "http://localhost:5173,"
        "http://127.0.0.1:5173"

    ).split(","),

    allow_methods=[
        "GET",
        "POST"
    ],

    allow_headers=[
        "Content-Type"
    ]
)


# ==================================================
# 4. ORIGINAL TEN-INPUT MODEL
# ==================================================

def infer(
    city,
    measurements,
    source,
    as_of,
    persist=True
):

    bundle = app.state.bundle

    inputs = pd.DataFrame(
        [measurements],
        columns=FEATURES
    )

    prediction = bundle["model"].predict(
        inputs
    )[0]

    value = int(
        np.rint(
            np.clip(
                prediction,
                0,
                500
            )
        )
    )

    record = {

        "city": city,

        "measurements": measurements,

        "source": source,

        "model_source": (
            bundle["info"]["training_source"]
        ),

        "created_at": datetime.now(
            timezone.utc
        ),

        "target_at": (
            as_of + timedelta(hours=24)
        ),

        "aqi": value,

        "category": category(value)
    }
    if persist:
        return db.save(record)
    return {**record, "id": None, "persisted": False}


# ==================================================
# 5. BACKEND HEALTH CHECK
# ==================================================

@app.get("/api/health")
def health():

    with db.engine.connect() as connection:

        connection.execute(
            text("SELECT 1")
        )

    return {

        "status": "ok",

        "data_mode": MODE,

        "model_source": (
            app.state.bundle["info"]["training_source"]
        ),

        "database_backend": db.engine.dialect.name
    }


# ==================================================
# 6. ORIGINAL MODEL INFORMATION
# ==================================================

@app.get("/api/ops/provider-cache")
def provider_cache_metrics():
    # Existing authentication middleware protects this non-public route.
    return provider_cache().stats()


@app.get("/api/model")
def model_info():

    return app.state.bundle["info"]


# ==================================================
# 7. SUPPORTED CITIES
# ==================================================

@app.get("/api/cities")
def cities():

    return {

        "cities": list(CITIES),

        "mode": MODE
    }


# ==================================================
# 8. LEGACY MONITORING API
# ==================================================

@app.post("/api/monitor")
async def monitor(

    city: str = Query(
        "Hyderabad",
        min_length=1,
        max_length=100
    )

):

    observation = await get_observation(
        city.strip()
    )

    if observation.get("cache_status") == "stale-cache":
        raise HTTPException(503, "Cannot persist a prediction from stale provider data")

    record = await run_in_threadpool(

        infer,

        observation["city"],

        observation["measurements"],

        observation["source"],

        datetime.fromisoformat(
            observation["observed_at"]
        )
    )

    return {

        **observation,

        "prediction": record
    }


# ==================================================
# 9. LIVE ENVIRONMENTAL OBSERVATIONS
# ==================================================

@app.get("/api/observations")
async def observations(

    city: str = Query(
        "Hyderabad",
        min_length=1,
        max_length=100
    )

):

    # Public lookups retain worldwide live observations; provider calls
    # are bounded by the separate public-provider rate bucket.
    return await get_observation(city.strip())


# ==================================================
# 10. MANUAL AQI PREDICTION
# ==================================================

@app.post("/api/predict")
def predict(payload: ManualPrediction):

    if not payload.city.strip():

        raise HTTPException(
            status_code=422,
            detail="City cannot be blank"
        )

    return infer(

        payload.city.strip(),

        payload.measurements.model_dump(),

        "manual",

        datetime.now(timezone.utc),
        persist=not app.state.security.public_access
    )


# ==================================================
# 11. ORIGINAL PREDICTION HISTORY
# ==================================================

@app.get("/api/history")
def history(

    city: str | None = Query(
        None,
        max_length=150
    ),

    limit: int = Query(
        50,
        ge=1,
        le=200
    )

):

    return {
        "items": db.history(
            city,
            limit
        )
    }


# ==================================================
# 12. GENERATE AND SAVE ADVANCED FORECAST
# ==================================================

@app.post("/api/temporal/run")
def run_temporal(

    city: str = Query(
        "Hyderabad",
        min_length=1,
        max_length=100
    )

):

    if MODE != "live":

        raise HTTPException(

            status_code=503,

            detail=(
                "Temporal forecasting requires "
                "live data mode"
            )
        )

    if app.state.security.public_access:
        # Visitors never start a provider-history fetch or persist forecasts.
        # The trusted scheduled worker owns forecast generation.
        result = cached_forecast(
            resolve_city(city), model_version(), utcnow(), scheduled_read=True
        )
        if result is None:
            raise HTTPException(404, "No fresh scheduled forecast is available. Try again after the next monitoring cycle.")
        return result
    return get_or_generate(city)


# ==================================================
# 13. ADVANCED FORECAST HISTORY
# ==================================================

@app.get("/api/temporal/history")
def temporal_history(

    city: str | None = Query(
        None,
        max_length=100
    ),

    limit: int = Query(
        50,
        ge=1,
        le=200
    )

):

    canonical_city = (

        resolve_city(city)

        if city

        else None
    )

    return {

        "items": forecast_history(
            canonical_city,
            limit
        )
    }


# AIRSENSE_PHASE10_INSTALLED
app.include_router(operations_router)
install_security(app)
