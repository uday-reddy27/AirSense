
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score
)

from xgboost import XGBRegressor
from .model import FEATURES


DATA_DIR = Path("data")
MODEL_DIR = Path("models")

HORIZON = 24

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


# ---------------------------------------------
# 1. Load historical datasets
# ---------------------------------------------

def load_data():

    paths = [
        DATA_DIR / "historical_aqi.csv",
        DATA_DIR / "historical_aqi_2026.csv"
    ]

    frames = []

    for path in paths:

        if not path.exists():

            raise FileNotFoundError(
                f"Dataset not found: {path}"
            )

        frame = pd.read_csv(path)

        print(
            f"Loaded {path.name}: "
            f"{len(frame):,} records"
        )

        frames.append(frame)

    df = pd.concat(
        frames,
        ignore_index=True
    )

    df["timestamp"] = pd.to_datetime(
        df["timestamp"],
        utc=True
    )

    df["city"] = df["city"].str.strip()

    if df.duplicated(
        ["city", "timestamp"]
    ).any():

        raise ValueError(
            "Duplicate city/timestamp records"
        )

    if not (
        df.timestamp == df.timestamp.dt.floor("h")
    ).all():

        raise ValueError(
            "Timestamps must align to UTC hours"
        )

    for column in [*FEATURES, "aqi"]:

        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    df = df.replace(
        [np.inf, -np.inf],
        np.nan
    )

    print(
        f"Combined dataset: {len(df):,} records"
    )

    return df.sort_values(
        ["city", "timestamp"]
    )


# ---------------------------------------------
# 2. Advanced feature engineering
# ---------------------------------------------

def create_features(df):

    frames = []

    for city, group in df.groupby("city"):

        print(
            f"Generating features for {city} ...",
            flush=True
        )

        group = (
            group.set_index("timestamp")
            .sort_index()
        )

        # Restore an exact hourly timeline.
        # Missing hours remain missing.
        hourly_index = pd.date_range(
            group.index.min(),
            group.index.max(),
            freq="h",
            tz="UTC"
        )

        group = group.reindex(hourly_index)

        group.index.name = "timestamp"

        features = {}

        # Current environmental measurements
        for column in FEATURES:

            features[column] = group[column]

        # Current AQI persistence baseline
        features["current_aqi"] = group["aqi"]

        # Historical lag features
        for column in [*POLLUTANTS, "aqi"]:

            for lag in LAGS:

                features[
                    f"{column}_lag_{lag}"
                ] = group[column].shift(lag)

        # Historical rolling statistics
        for column in [*POLLUTANTS, "aqi"]:

            for window in WINDOWS:

                rolling = group[column].rolling(
                    window=window,
                    min_periods=window
                )

                features[
                    f"{column}_mean_{window}"
                ] = rolling.mean()

                features[
                    f"{column}_std_{window}"
                ] = rolling.std()

        # AQI movement features
        for lag in LAGS:

            features[
                f"aqi_change_{lag}"
            ] = (
                group["aqi"]
                - group["aqi"].shift(lag)
            )

        # Time and seasonal features
        hour = (
            group.index.hour
            + group.index.minute / 60
        )

        month = group.index.month

        features["hour_sin"] = np.sin(
            2 * np.pi * hour / 24
        )

        features["hour_cos"] = np.cos(
            2 * np.pi * hour / 24
        )

        features["month_sin"] = np.sin(
            2 * np.pi * (month - 1) / 12
        )

        features["month_cos"] = np.cos(
            2 * np.pi * (month - 1) / 12
        )

        # Create engineered DataFrame
        engineered = pd.DataFrame(
            features,
            index=group.index
        )

        engineered["city"] = city

        # Exact 24-hour future AQI
        engineered["target"] = (
            group["aqi"].shift(-HORIZON)
        )

        # Model learns the AQI change
        engineered["residual_target"] = (
            engineered["target"]
            - engineered["current_aqi"]
        )

        # Drop rows with unavailable history
        # or unavailable future labels.
        engineered = (
            engineered.replace(
                [np.inf, -np.inf],
                np.nan
            )
            .dropna()
            .reset_index()
        )

        frames.append(engineered)

    result = pd.concat(
        frames,
        ignore_index=True
    )

    return result.sort_values(
        ["timestamp", "city"]
    )


# ---------------------------------------------
# 3. Chronological dataset splitting
# ---------------------------------------------

def split_data(df):

    validation_start = pd.Timestamp(
        "2026-07-01",
        tz="UTC"
    )

    test_start = pd.Timestamp(
        "2026-09-01",
        tz="UTC"
    )

    test_end = pd.Timestamp(
        "2026-11-01",
        tz="UTC"
    )

    horizon = pd.Timedelta(
        hours=HORIZON
    )

    target_time = (
        df["timestamp"] + horizon
    )

    train = df[
        target_time < validation_start
    ]

    validation = df[
        (
            df.timestamp
            >= validation_start
        )
        & (target_time < test_start)
    ]

    test = df[
        (df.timestamp >= test_start)
        & (target_time < test_end)
    ]

    if min(
        len(train),
        len(validation),
        len(test)
    ) < 100:

        raise ValueError(
            "Insufficient data for chronological split"
        )

    return train, validation, test, test_start


# ---------------------------------------------
# 4. Evaluation metrics
# ---------------------------------------------

def evaluate(actual, predicted):

    actual = np.asarray(actual)

    predicted = np.clip(
        np.asarray(predicted),
        0,
        500
    )

    return {

        "mae": float(
            mean_absolute_error(
                actual,
                predicted
            )
        ),

        "rmse": float(
            np.sqrt(
                mean_squared_error(
                    actual,
                    predicted
                )
            )
        ),

        "r2": (
            float(
                r2_score(actual, predicted)
            )
            if np.unique(actual).size > 1
            else None
        )
    }


# ---------------------------------------------
# 5. Define the XGBoost residual model
# ---------------------------------------------

def create_model():

    return XGBRegressor(

        n_estimators=400,

        max_depth=5,

        learning_rate=0.035,

        subsample=0.85,

        colsample_bytree=0.85,

        min_child_weight=5,

        reg_alpha=0.1,

        reg_lambda=2.0,

        objective="reg:squarederror",

        tree_method="hist",

        random_state=42,

        n_jobs=2
    )


# ---------------------------------------------
# 6. Main training pipeline
# ---------------------------------------------

def main():

    print("=" * 65)
    print("AIRSENSE ADVANCED TEMPORAL FORECASTING")
    print("=" * 65)

    raw = load_data()

    dataset = create_features(raw)

    excluded = [
        "timestamp",
        "city",
        "target",
        "residual_target"
    ]

    feature_columns = [
        column
        for column in dataset.columns
        if column not in excluded
    ]

    train, validation, test, test_start = (
        split_data(dataset)
    )

    print("\nDataset Information")
    print("-" * 65)

    print(
        f"Engineered features: "
        f"{len(feature_columns)}"
    )

    print(f"Training rows: {len(train):,}")

    print(
        f"Validation rows: {len(validation):,}"
    )

    print(f"Testing rows: {len(test):,}")

    print("\nTraining residual XGBoost model ...")

    model = create_model()

    model.fit(
        train[feature_columns],
        train["residual_target"]
    )

    # -----------------------------------------
    # 7. Validation-based blending
    # -----------------------------------------

    validation_residuals = model.predict(
        validation[feature_columns]
    )

    validation_results = {}

    weights = [
        0.0,
        0.25,
        0.50,
        0.75,
        1.0
    ]

    for weight in weights:

        prediction = (
            validation["current_aqi"]
            + weight * validation_residuals
        )

        metrics = evaluate(
            validation["target"],
            prediction
        )

        validation_results[
            str(weight)
        ] = metrics

        print(
            f"Weight {weight:.2f} | "
            f"Validation MAE: "
            f"{metrics['mae']:.4f}"
        )

    best_weight = min(

        weights,

        key=lambda weight: (
            validation_results[
                str(weight)
            ]["mae"]
        )
    )

    print(
        f"\nSelected blend weight: {best_weight}"
    )

    # -----------------------------------------
    # 8. Refit without accessing test labels
    # -----------------------------------------

    final_train = dataset[
        dataset.timestamp
        + pd.Timedelta(hours=HORIZON)
        < test_start
    ]

    model = create_model()

    model.fit(
        final_train[feature_columns],
        final_train["residual_target"]
    )

    # -----------------------------------------
    # 9. Evaluate on untouched test period
    # -----------------------------------------

    test_residuals = model.predict(
        test[feature_columns]
    )

    predictions = np.clip(

        test["current_aqi"].to_numpy()

        + best_weight * test_residuals,

        0,
        500
    )

    model_metrics = evaluate(
        test["target"],
        predictions
    )

    persistence_metrics = evaluate(
        test["target"],
        test["current_aqi"]
    )

    baseline_mae = persistence_metrics["mae"]

    model_mae = model_metrics["mae"]

    improvement = (

        100 * (
            baseline_mae - model_mae
        ) / baseline_mae

        if baseline_mae > 0

        else None
    )

    beats_persistence = (
        best_weight > 0
        and model_mae < baseline_mae
    )

    # -----------------------------------------
    # 10. Evaluate individual cities
    # -----------------------------------------

    city_data = test.assign(
        prediction=predictions
    )

    city_metrics = {}

    for city, group in city_data.groupby("city"):

        city_metrics[city] = {

            "model": evaluate(
                group["target"],
                group["prediction"]
            ),

            "persistence": evaluate(
                group["target"],
                group["current_aqi"]
            ),

            "rows": len(group)
        }

    # -----------------------------------------
    # 11. Save model and evaluation report
    # -----------------------------------------

    report = {

        "algorithm": (
            "Persistence"
            if best_weight == 0
            else "Residual XGBoost"
        ),

        "training_source": "historical_proxy",

        "forecast_horizon": HORIZON,

        "target_description": (
            "Historical provider-derived "
            "AQI proxy, not official CPCB AQI"
        ),

        "feature_count": len(feature_columns),

        "features": feature_columns,

        "blend_weight": best_weight,

        "training_rows": len(final_train),

        "validation_rows": len(validation),

        "test_rows": len(test),

        "test_period": {

            "start": str(
                test.timestamp.min()
            ),

            "end": str(
                test.timestamp.max()
            )
        },

        "model_metrics": model_metrics,

        "persistence_metrics": (
            persistence_metrics
        ),

        "mae_improvement_percent": improvement,

        "beats_persistence": beats_persistence,

        "validation_results": validation_results,

        "city_metrics": city_metrics,

        "feature_importance": {

            name: float(value)

            for name, value in zip(

                feature_columns,

                model.feature_importances_
            )
        }
    }

    MODEL_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    joblib.dump(

        {

            "model": model,

            "features": feature_columns,

            "blend_weight": best_weight,

            "report": report
        },

        MODEL_DIR / "aqi_temporal.joblib"
    )

    report_path = (
        MODEL_DIR / "aqi_temporal.json"
    )

    report_path.write_text(

        json.dumps(
            report,
            indent=2,
            allow_nan=False
        ),

        encoding="utf-8"
    )

    # -----------------------------------------
    # 12. Print final results
    # -----------------------------------------

    print("\n" + "=" * 65)
    print("FINAL TEST EVALUATION")
    print("=" * 65)

    print(
        f"Model MAE: "
        f"{model_metrics['mae']:.4f}"
    )

    print(
        f"Model RMSE: "
        f"{model_metrics['rmse']:.4f}"
    )

    print(
        f"Model R2: "
        f"{model_metrics['r2']}"
    )

    print(
        f"Persistence MAE: "
        f"{baseline_mae:.4f}"
    )

    print(
        f"MAE improvement (%): "
        f"{improvement}"
    )

    print(
        f"Beats persistence: "
        f"{beats_persistence}"
    )

    print(
        f"\nModel saved: "
        f"{MODEL_DIR / 'aqi_temporal.joblib'}"
    )

    print(
        f"Report saved: {report_path}"
    )

    if beats_persistence:

        print(
            "\nSUCCESS: Temporal model "
            "outperformed persistence "
            "on the final test period."
        )

    else:

        print(
            "\nWARNING: Do not deploy this "
            "model as an improved ML forecast."
        )


if __name__ == "__main__":

    main()