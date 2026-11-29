
import argparse
import json

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from .temporal import (
    MODEL_FILE,
    load_temporal_model,
    make_features
)

from .forecast_store import model_version
from .model import CITIES


# ==================================================
# 1. CONFIGURATION
# ==================================================

BASE_DIR = Path(
    __file__
).resolve().parents[1]

DEFAULT_CSV = (

    BASE_DIR

    / "data"

    / "historical_aqi_2026.csv"
)

OUTPUT_FILE = MODEL_FILE.with_name(
    "aqi_temporal_shap.json"
)


# ==================================================
# 2. LOAD HISTORICAL FEATURE SAMPLES
# ==================================================

def load_samples(
    csv_path,
    samples_per_city,
    columns
):

    frame = pd.read_csv(csv_path)

    frame["timestamp"] = pd.to_datetime(

        frame["timestamp"],

        utc=True,

        errors="raise"
    )

    samples = []

    city_counts = {}

    for city in CITIES:

        group = frame.loc[

            frame["city"] == city

        ].copy()

        if group.empty:

            continue

        group = group.set_index(
            "timestamp"
        ).sort_index()

        features = make_features(group)

        if list(features.columns) != list(columns):

            raise RuntimeError(

                "Historical feature schema does not "
                "match the trained model."
            )

        # Use the most recent 30-day window
        # available for each city.

        if features.empty:

            continue

        cutoff = (

            features.index.max()

            - pd.Timedelta(days=30)
        )

        features = features.loc[

            features.index >= cutoff,

            columns
        ]

        if features.empty:

            continue

        # Deterministic sampling across the window.

        indices = np.linspace(

            0,

            len(features) - 1,

            min(
                len(features),
                samples_per_city
            ),

            dtype=int
        )

        selected = features.iloc[

            np.unique(indices)
        ]

        samples.append(selected)

        city_counts[city] = len(selected)

        print(

            f"{city}: {len(selected)} "
            "explanation samples"
        )

    if not samples:

        raise RuntimeError(

            "No valid feature samples are available."
        )

    combined = pd.concat(samples)

    return combined, city_counts


# ==================================================
# 3. GENERATE NATIVE XGBOOST TREESHAP VALUES
# ==================================================

def generate_report(
    csv_path,
    samples_per_city
):

    bundle = load_temporal_model()

    model = bundle["model"]

    columns = list(bundle["features"])

    weight = float(
        bundle["blend_weight"]
    )

    features, city_counts = load_samples(

        csv_path,

        samples_per_city,

        columns
    )

    booster = model.get_booster()

    matrix = xgb.DMatrix(
        features
    )

    best_iteration = getattr(

        model,

        "best_iteration",

        None
    )

    iteration_range = (

        (0, best_iteration + 1)

        if best_iteration is not None

        else (0, 0)
    )

    print("\nCalculating TreeSHAP contributions ...")

    contributions = booster.predict(

        matrix,

        pred_contribs=True,

        approx_contribs=False,

        iteration_range=iteration_range
    )

    contributions = np.asarray(
        contributions,
        dtype=float
    )

    if contributions.shape != (

        len(features),

        len(columns) + 1
    ):

        raise RuntimeError(

            "Unexpected SHAP contribution dimensions."
        )

    if not np.isfinite(contributions).all():

        raise RuntimeError(

            "Non-finite SHAP values detected."
        )

    # Validate additivity against the existing
    # residual model's predictions.

    predictions = np.asarray(

        model.predict(features),

        dtype=float
    ).reshape(-1)

    reconstructed = contributions.sum(
        axis=1
    )

    if not np.allclose(

        reconstructed,

        predictions,

        rtol=1e-4,

        atol=0.02
    ):

        raise RuntimeError(

            "SHAP additivity verification failed."
        )

    # Apply the residual model's blend weight.

    scaled = contributions * weight

    feature_values = scaled[:, :-1]

    bias = scaled[:, -1]

    importance = np.abs(

        feature_values

    ).mean(axis=0)

    rankings = sorted(

        [

            {

                "feature": name,

                "mean_abs_shap": float(value)
            }

            for name, value in zip(

                columns,

                importance
            )
        ],

        key=lambda item: item["mean_abs_shap"],

        reverse=True
    )

    # Explain the residual correction rather than
    # claiming that SHAP alone reconstructs the
    # complete clipped AQI forecast.

    report = {

        "method": "Native XGBoost TreeSHAP",

        "model_version": model_version(),

        "algorithm": bundle["report"]["algorithm"],

        "generated_at": datetime.now(

            timezone.utc

        ).isoformat(),

        "dataset": Path(csv_path).name,

        "sample_count": len(features),

        "city_counts": city_counts,

        "sample_start": features.index.min().isoformat(),

        "sample_end": features.index.max().isoformat(),

        "feature_count": len(columns),

        "blend_weight": weight,

        "mean_bias": float(bias.mean()),

        "additivity_max_error": float(

            np.abs(
                reconstructed - predictions
            ).max()
        ),

        "importance": rankings,

        "note": (

            "Mean absolute SHAP contributions explain "
            "the blended residual AQI correction "
            "on historical samples. They exclude the "
            "separate persistence term, final clipping "
            "and rounding. They are not causal effects "
            "or live forecast-specific explanations."
        )
    }

    temporary = OUTPUT_FILE.with_suffix(
        ".json.tmp"
    )

    temporary.write_text(

        json.dumps(

            report,

            indent=2,

            allow_nan=False
        ),

        encoding="utf-8"
    )

    temporary.replace(OUTPUT_FILE)

    print("\n" + "=" * 55)

    print("AIRSENSE MODEL EXPLAINABILITY REPORT")

    print("=" * 55)

    print("Features:", len(columns))

    print("Historical samples:", len(features))

    print("SHAP additivity: PASSED")

    print("\nTop 10 residual model features:")

    for index, item in enumerate(

        rankings[:10],

        start=1
    ):

        print(

            f"{index:2}. "

            f"{item['feature']:25} "

            f"{item['mean_abs_shap']:.5f}"
        )

    print("\nReport saved:", OUTPUT_FILE)

    return report


# ==================================================
# 4. COMMAND LINE EXECUTION
# ==================================================

def main():

    parser = argparse.ArgumentParser(

        description="AirSense TreeSHAP explainability"
    )

    parser.add_argument(

        "--csv",

        type=Path,

        default=DEFAULT_CSV
    )

    parser.add_argument(

        "--samples-per-city",

        type=int,

        default=80
    )

    args = parser.parse_args()

    if not 1 <= args.samples_per_city <= 500:

        parser.error(

            "Samples per city must be between 1 and 500."
        )

    generate_report(

        args.csv,

        args.samples_per_city
    )


if __name__ == "__main__":

    main()