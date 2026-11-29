
import argparse
import json

from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from sklearn.ensemble import RandomForestRegressor

from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score
)

from xgboost import XGBRegressor

from .model import FEATURES


# Forecast duration
HORIZON = pd.Timedelta(hours=24)

LABEL = (
    "Six-pollutant AQI-style proxy derived from "
    "OpenWeather historical pollution and Open-Meteo "
    "ERA5 weather; not official CPCB station AQI."
)


# Load and preprocess the historical dataset
def prepare(csv):

    df = pd.read_csv(csv)

    required_columns = [
        "timestamp",
        "city",
        *FEATURES,
        "aqi"
    ]

    missing = set(required_columns) - set(df.columns)

    if missing:
        raise ValueError(
            f"Missing columns: {sorted(missing)}"
        )

    df = df[required_columns].copy()

    df["timestamp"] = pd.to_datetime(
        df["timestamp"],
        utc=True,
        errors="raise"
    )

    df["city"] = (
        df["city"]
        .astype("string")
        .str.strip()
    )

    df = df[
        df.city.notna()
        & df.city.ne("")
        & df.timestamp.notna()
    ]

    if df.duplicated(
        ["city", "timestamp"]
    ).any():
        raise ValueError(
            "Duplicate city/timestamp rows"
        )

    if not (
        df.timestamp == df.timestamp.dt.floor("h")
    ).all():
        raise ValueError(
            "All timestamps must align to UTC hours"
        )

    for column in [*FEATURES, "aqi"]:

        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    df = (
        df.replace([np.inf, -np.inf], np.nan)
        .dropna()
    )

    # Validate environmental values
    if (
        not df.aqi.between(0, 500).all()
        or (
            df[
                [
                    "pm25", "pm10", "no2",
                    "so2", "co", "o3",
                    "wind_speed"
                ]
            ] < 0
        ).any().any()
        or not df.humidity.between(0, 100).all()
        or not df.pressure.between(300, 1150).all()
        or not df.temperature.between(-90, 65).all()
    ):
        raise ValueError(
            "Out-of-range measurements or AQI"
        )

    # Create an exact 24-hour future AQI target
    targets = df[
        ["city", "timestamp", "aqi"]
    ].rename(
        columns={"aqi": "target"}
    )

    targets["timestamp"] -= HORIZON

    df = df.merge(
        targets,
        on=["city", "timestamp"],
        validate="one_to_one"
    )

    return (
        df.sort_values("timestamp")
        .reset_index(drop=True)
    )


# Chronological training, validation and testing
def split(df):

    timestamps = (
        df.timestamp.drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )

    if len(timestamps) < 24 * 30:
        raise ValueError(
            "Need at least 30 days of matched hourly "
            "coverage. A full year is recommended."
        )

    validation_start = timestamps.iloc[
        int(0.6 * len(timestamps))
    ]

    test_start = timestamps.iloc[
        int(0.8 * len(timestamps))
    ]

    # Purge the 24-hour target overlap
    train_df = df[
        df.timestamp + HORIZON < validation_start
    ]

    validation_df = df[
        (df.timestamp >= validation_start)
        & (
            df.timestamp + HORIZON
            < test_start
        )
    ]

    test_df = df[
        df.timestamp >= test_start
    ]

    if min(
        len(train_df),
        len(validation_df),
        len(test_df)
    ) < 100:

        raise ValueError(
            "Insufficient samples after chronological purge"
        )

    return (
        train_df,
        validation_df,
        test_df,
        validation_start,
        test_start
    )


# Calculate evaluation metrics
def score(df, predictions):

    predictions = np.clip(
        predictions,
        0,
        500
    )

    actual = df.target

    mae = mean_absolute_error(
        actual,
        predictions
    )

    rmse = np.sqrt(
        mean_squared_error(
            actual,
            predictions
        )
    )

    r2 = (
        float(r2_score(actual, predictions))
        if actual.nunique() > 1
        else None
    )

    return {
        "mae": float(mae),
        "rmse": float(rmse),
        "r2": r2
    }


# Complete training pipeline
def train(csv, output, station=False):

    csv = Path(csv)
    output = Path(output)

    # Verify dataset provenance
    if not station:

        metadata_path = csv.with_suffix(
            ".metadata.json"
        )

        if not metadata_path.exists():
            raise ValueError(
                "Missing collector metadata. "
                "Run app.historical first."
            )

        provenance = json.loads(
            metadata_path.read_text(
                encoding="utf-8"
            )
        )

        if provenance.get("source") != "historical_proxy":
            raise ValueError(
                "Unexpected dataset provenance"
            )

    else:

        provenance = {
            "source": "station_csv",
            "note": (
                "User-supplied station AQI labels. "
                "Provenance not independently verified."
            )
        }

    # Prepare dataset
    df = prepare(csv)

    (
        train_df,
        validation_df,
        test_df,
        validation_start,
        test_start
    ) = split(df)

    print("\nDataset Information")
    print("-" * 50)
    print(f"Training rows: {len(train_df):,}")
    print(f"Validation rows: {len(validation_df):,}")
    print(f"Testing rows: {len(test_df):,}")
    print("-" * 50)

    # Define machine learning models
    models = {

        "XGBoost": XGBRegressor(
            n_estimators=300,
            max_depth=5,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.85,
            objective="reg:squarederror",
            random_state=42,
            n_jobs=2,
            tree_method="hist"
        ),

        "Random Forest": RandomForestRegressor(
            n_estimators=120,
            max_depth=14,
            min_samples_leaf=4,
            random_state=42,
            n_jobs=2
        )
    }

    # Persistence baseline:
    # tomorrow's AQI is assumed to equal today's AQI.
    validation = {
        "Persistence": score(
            validation_df,
            validation_df.aqi
        )
    }

    # Train and compare candidate models
    for name, model in models.items():

        print(
            f"\nTraining {name} ...",
            flush=True
        )

        model.fit(
            train_df[FEATURES],
            train_df.target
        )

        predictions = model.predict(
            validation_df[FEATURES]
        )

        validation[name] = score(
            validation_df,
            predictions
        )

        print(
            name,
            validation[name],
            flush=True
        )

    # Select the best regression model
    winner = min(
        models,
        key=lambda name: validation[name]["mae"]
    )

    model = models[winner]

    print(
        f"\nSelected model: {winner}"
    )

    # Refit on eligible data preceding the test period
    final_train = df[
        df.timestamp + HORIZON < test_start
    ]

    model.fit(
        final_train[FEATURES],
        final_train.target
    )

    # Evaluate using the untouched test dataset
    test_predictions = model.predict(
        test_df[FEATURES]
    )

    metrics = score(
        test_df,
        test_predictions
    )

    baseline = score(
        test_df,
        test_df.aqi
    )

    metrics.update(
        persistence_mae=baseline["mae"],
        train_rows=len(final_train),
        test_rows=len(test_df),
        test_start=test_start.isoformat()
    )

    if metrics["r2"] is None:
        raise ValueError(
            "Test labels are constant; "
            "R² cannot be meaningfully calculated"
        )

    # Calculate city-wise performance
    per_city = {}

    city_results = test_df.assign(
        pred=np.clip(
            test_predictions,
            0,
            500
        )
    )

    for city, group in city_results.groupby("city"):

        per_city[str(city)] = {
            **score(group, group.pred),

            "persistence_mae": score(
                group,
                group.aqi
            )["mae"],

            "rows": len(group)
        }

    # Feature importance
    feature_importance = {
        name: float(value)
        for name, value in zip(
            FEATURES,
            model.feature_importances_
        )
    }

    # Store model information
    info = {

        "training_source": (
            "station_csv"
            if station
            else "historical_proxy"
        ),

        "algorithm": winner,

        "horizon_hours": 24,

        "features": FEATURES,

        "metrics": metrics,

        "feature_importance": feature_importance,

        "label": (
            "User-supplied station AQI "
            "(verify provenance and standard)"
            if station
            else LABEL
        ),

        "provenance": provenance,

        "validation": validation,

        "validation_rows": len(validation_df),

        "validation_start": (
            validation_start.isoformat()
        ),

        "test_baseline": baseline,

        "test_by_city": per_city,

        "beats_persistence": (
            metrics["mae"] < baseline["mae"]
        ),

        "trained_cities": sorted(
            df.city.unique().tolist()
        ),

        "training_start": (
            df.timestamp.min().isoformat()
        ),

        "training_end": (
            df.timestamp.max().isoformat()
        )
    }

    # Save the new model without overwriting the old model
    output.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    joblib.dump(
        {
            "model": model,
            "info": info
        },
        output
    )

    # Save evaluation metrics
    output.with_suffix(".json").write_text(
        json.dumps(
            info,
            indent=2,
            allow_nan=False
        ),
        encoding="utf-8"
    )

    print("\nFinal Model Evaluation")
    print("=" * 50)

    print(
        json.dumps(
            info,
            indent=2,
            allow_nan=False
        )
    )

    print(
        f"\nCandidate saved: {output}"
    )

    if not info["beats_persistence"]:

        print(
            "\nWARNING: The trained model did not beat "
            "the persistence baseline. Do not deploy "
            "without further investigation."
        )

    return info


# Command line execution
if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="AirSense historical model training"
    )

    parser.add_argument(
        "--csv",
        type=Path,
        default=Path("data/historical_aqi.csv")
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=Path("models/aqi_historical.joblib")
    )

    parser.add_argument(
        "--station-csv",
        action="store_true",
        help="Use independently verified hourly station AQI data"
    )

    args = parser.parse_args()

    train(
        args.csv,
        args.output,
        args.station_csv
    )