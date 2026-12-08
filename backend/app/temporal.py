
import os

from pathlib import Path
from functools import lru_cache

import httpx
import joblib
import numpy as np
import pandas as pd

from fastapi import APIRouter, HTTPException, Query

from .model import FEATURES, CITIES, category
from .provider_cache import runtime_fetch as fetch

from .historical import (
    WEATHER,
    pollution_frame,
    proxy
)


# ==================================================
# TEMPORAL FORECAST API CONFIGURATION
# ==================================================

router = APIRouter(
    prefix="/api/temporal",
    tags=["Temporal forecast"]
)

MODEL_FILE = (
    Path(__file__).resolve().parents[1]
    / "models"
    / "aqi_temporal.joblib"
)

POLLUTANTS = [
    "pm25",
    "pm10",
    "no2",
    "so2",
    "co",
    "o3"
]

LAGS = [3, 6, 12, 24]

WINDOWS = [6, 24]


# ==================================================
# 1. TEMPORAL FEATURE ENGINEERING
# ==================================================

def make_features(frame):
    """
    Generate the same 75 features used during
    temporal model training.

    Future AQI labels are not required for inference.
    """

    g = frame.sort_index()

    if g.index.has_duplicates:
        raise ValueError(
            "Duplicate hourly timestamps"
        )

    g = g.reindex(
        pd.date_range(
            g.index.min(),
            g.index.max(),
            freq="h",
            tz="UTC"
        )
    )

    # Original ten environmental features
    f = {
        name: g[name]
        for name in FEATURES
    }

    # Current AQI proxy
    f["current_aqi"] = g["aqi"]

    # Historical lag features
    for name in [*POLLUTANTS, "aqi"]:

        for lag in LAGS:

            f[f"{name}_lag_{lag}"] = (
                g[name].shift(lag)
            )

    # Historical rolling statistics
    for name in [*POLLUTANTS, "aqi"]:

        for window in WINDOWS:

            rolling = g[name].rolling(
                window,
                min_periods=window
            )

            f[f"{name}_mean_{window}"] = (
                rolling.mean()
            )

            f[f"{name}_std_{window}"] = (
                rolling.std()
            )

    # AQI movement features
    for lag in LAGS:

        f[f"aqi_change_{lag}"] = (
            g["aqi"] - g["aqi"].shift(lag)
        )

    # Temporal and seasonal features
    hour = (
        g.index.hour
        + g.index.minute / 60
    )

    month = g.index.month

    f["hour_sin"] = np.sin(
        2 * np.pi * hour / 24
    )

    f["hour_cos"] = np.cos(
        2 * np.pi * hour / 24
    )

    f["month_sin"] = np.sin(
        2 * np.pi * (month - 1) / 12
    )

    f["month_cos"] = np.cos(
        2 * np.pi * (month - 1) / 12
    )

    # Do not fabricate missing environmental records.
    return (
        pd.DataFrame(f, index=g.index)
        .replace([np.inf, -np.inf], np.nan)
        .dropna()
    )


# ==================================================
# 2. LOAD THE TRAINED TEMPORAL MODEL
# ==================================================

@lru_cache(maxsize=1)
def load_temporal_model():

    try:

        # Load only your own trusted model artifact.
        bundle = joblib.load(MODEL_FILE)

        columns = bundle["features"]

        report = bundle["report"]

        weight = float(
            bundle["blend_weight"]
        )

        # Validate model compatibility and evaluation
        if (
            len(columns) != 75
            or len(set(columns)) != 75
            or bundle["model"].n_features_in_ != 75
            or not report["beats_persistence"]
            or not 0 < weight <= 1
            or report["forecast_horizon"] != 24
            or report["training_source"]
            != "historical_proxy"
        ):

            raise ValueError(
                "Invalid model metadata"
            )

        return bundle

    except Exception:

        raise HTTPException(
            status_code=503,
            detail=(
                "Temporal model missing, "
                "incompatible or not validated."
            )
        ) from None


# ==================================================
# 3. VALIDATE THE SELECTED CITY
# ==================================================

def resolve_city(city):

    name = (
        city.split(",")[0]
        .strip()
        .casefold()
    )

    country = (
        city.partition(",")[2]
        .strip()
        .casefold()
    )

    if country in ("", "in", "india"):

        for candidate in CITIES:

            if candidate.casefold() == name:

                return candidate

    raise HTTPException(
        status_code=422,
        detail=(
            "Supported cities: "
            + ", ".join(CITIES)
        )
    )


# ==================================================
# 4. COLLECT RECENT ENVIRONMENTAL HISTORY
# ==================================================

def recent_history(city):

    key = os.getenv(
        "OPENWEATHER_API_KEY", ""
    ).strip()

    if not key:

        raise HTTPException(
            status_code=503,
            detail="OpenWeather API key is missing."
        )

    # Retrieve 96 completed hourly records.
    end = (
        pd.Timestamp.now(tz="UTC").floor("h")
        - pd.Timedelta(hours=1)
    )

    start = end - pd.Timedelta(hours=95)

    timeline = pd.date_range(
        start,
        end,
        freq="h",
        tz="UTC"
    )

    try:

        with httpx.Client(
            timeout=30,
            follow_redirects=False
        ) as client:

            # --------------------------------------
            # Geographic coordinates
            # --------------------------------------

            places = fetch(

                client,

                "https://api.openweathermap.org/geo/1.0/direct",

                {
                    "q": city + ",IN",
                    "limit": 1,
                    "appid": key
                },

                "OpenWeather geocoding"
            )

            if (
                not places
                or places[0].get("country") != "IN"
            ):

                raise ValueError(
                    "City coordinates unavailable"
                )

            lat = places[0]["lat"]
            lon = places[0]["lon"]

            # --------------------------------------
            # Historical pollution data
            # --------------------------------------

            pollution = fetch(

                client,

                "https://api.openweathermap.org/data/2.5/air_pollution/history",

                {
                    "lat": lat,
                    "lon": lon,

                    "start": int(
                        start.timestamp()
                    ),

                    "end": int(
                        end.timestamp()
                    ) + 3599,

                    "appid": key
                },

                "OpenWeather history"
            )

            p = pollution_frame(
                pollution["list"]
            ).reindex(timeline)

            # --------------------------------------
            # Recent hourly weather data
            # --------------------------------------

            weather = fetch(

                client,

                "https://api.open-meteo.com/v1/forecast",

                {
                    "latitude": lat,
                    "longitude": lon,

                    "hourly": ",".join(
                        WEATHER.values()
                    ),

                    "past_days": 5,

                    "forecast_days": 1,

                    "timezone": "GMT",

                    "wind_speed_unit": "ms"
                },

                "Open-Meteo recent weather"
            )

            h = weather["hourly"]

            w = pd.DataFrame(

                {
                    k: h[v]
                    for k, v in WEATHER.items()
                },

                index=pd.to_datetime(
                    h["time"],
                    utc=True
                )
            )

            w = w.apply(
                pd.to_numeric,
                errors="coerce"
            )

            if w.index.has_duplicates:

                raise ValueError(
                    "Duplicate weather timestamps"
                )

        # ------------------------------------------
        # Calculate the same AQI proxy used in training
        # ------------------------------------------

        p["aqi"] = proxy(p)

        frame = (
            p.join(w, how="left")
            .replace([np.inf, -np.inf], np.nan)
        )

        # ------------------------------------------
        # Validate environmental measurements
        # ------------------------------------------

        valid = (

            frame.humidity.between(0, 100)

            & frame.pressure.between(300, 1150)

            & frame.temperature.between(-90, 65)

            & frame.wind_speed.between(0, 120)
        )

        return (
            frame.where(valid, np.nan, axis=0)
            .dropna(subset=FEATURES + ["aqi"])
        )

    except (
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        IndexError
    ) as error:

        detail = (

            str(error)

            if isinstance(error, RuntimeError)

            else "Incomplete or invalid provider history."
        )

        raise HTTPException(
            status_code=502,
            detail=detail
        ) from None


# ==================================================
# 5. TEMPORAL MODEL INFORMATION API
# ==================================================

@router.get("/model")
def temporal_model():

    bundle = load_temporal_model()

    return bundle["report"]


# ==================================================
# 6. ADVANCED LIVE AQI FORECAST API
# ==================================================

@router.get("/forecast")
def temporal_forecast(

    city: str = Query(
        default="Hyderabad",
        min_length=1,
        max_length=100
    )

):

    city = resolve_city(city)

    bundle = load_temporal_model()

    # Retrieve recent environmental history
    raw = recent_history(city)

    if raw.empty:

        raise HTTPException(
            status_code=503,
            detail="No usable recent history."
        )

    # Generate all 75 model features
    rows = make_features(raw)

    if rows.empty:

        raise HTTPException(
            status_code=503,
            detail=(
                "Not enough uninterrupted hourly "
                "history for 75 features."
            )
        )

    # Select the latest complete hourly record
    row = rows.tail(1)

    observed_at = row.index[0]

    age_hours = (
        pd.Timestamp.now(tz="UTC")
        - observed_at
    ).total_seconds() / 3600

    # Reject stale or invalid input timestamps
    if not 0 <= age_hours <= 6:

        raise HTTPException(
            status_code=503,
            detail=(
                "Latest complete historical inputs "
                "are more than six hours old."
            )
        )

    columns = bundle["features"]

    # Validate feature names and ordering
    if list(row.columns) != list(columns):

        raise HTTPException(
            status_code=500,
            detail="Temporal feature schema mismatch."
        )

    current_aqi = float(
        row["current_aqi"].iloc[0]
    )

    predicted_change = float(

        bundle["model"].predict(
            row[columns]
        )[0]

    ) * float(bundle["blend_weight"])

    if not np.isfinite(predicted_change):

        raise HTTPException(
            status_code=500,
            detail="Invalid model prediction."
        )

    # Residual forecasting
    predicted_aqi = float(

        np.clip(

            current_aqi + predicted_change,

            0,

            500
        )
    )

    value = int(round(predicted_aqi))

    report = bundle["report"]

    # Forecast target is exactly 24 hours after input time
    target_at = (
        observed_at + pd.Timedelta(hours=24)
    )

    # Return prediction and evaluation information
    return {

        "city": city,

        "current_aqi": round(
            current_aqi, 2
        ),

        "predicted_aqi": value,

        "category": category(value),

        "predicted_change": round(
            predicted_aqi - current_aqi,
            2
        ),

        "observed_at": (
            observed_at.isoformat()
        ),

        "target_at": (
            target_at.isoformat()
        ),

        "input_age_hours": round(
            age_hours, 2
        ),

        "horizon_hours": 24,

        "algorithm": report["algorithm"],

        "feature_count": len(columns),

        "metrics": report["model_metrics"],

        "baseline": report["persistence_metrics"],

        "improvement_percent": (
            report["mae_improvement_percent"]
        ),

        "measurements": {

            name: float(row[name].iloc[0])

            for name in FEATURES
        },

        "note": (
            "Experimental provider-derived AQI proxy, "
            "not official CPCB AQI. Recent weather "
            "estimates differ from ERA5 training data."
        )
    }