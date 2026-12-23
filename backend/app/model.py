"""A small 24-hour-ahead AQI model (ridge regression on lags and time of day),
reported honestly against a 'same as now' baseline on held-out data."""

from __future__ import annotations

import numpy as np

HORIZON = 24
LAGS = (0, 1, 2, 3, 6, 12, 23)


def _features(values: np.ndarray, hours: np.ndarray, i: int) -> list[float]:
    window = values[i - 23 : i + 1]
    angle = 2 * np.pi * ((hours[i] + HORIZON) % 24) / 24
    return [1.0, *(values[i - lag] for lag in LAGS), window.mean(), window.min(), window.max(), np.sin(angle), np.cos(angle)]


def _fit(x: np.ndarray, y: np.ndarray, alpha: float = 10.0) -> np.ndarray:
    penalty = alpha * np.eye(x.shape[1])
    penalty[0, 0] = 0.0
    return np.linalg.solve(x.T @ x + penalty, x.T @ y)


def train(points: list[tuple[int, float]]) -> dict | None:
    """points: (hour_of_day, aqi), one per consecutive hour. Returns the prediction
    for 24 h after the last point, with test errors, or None if data is too short."""
    if len(points) < 120:
        return None
    hours = np.array([h for h, _ in points])
    values = np.array([v for _, v in points], dtype=float)
    idx = range(23, len(values) - HORIZON)
    x = np.array([_features(values, hours, i) for i in idx])
    y = np.array([values[i + HORIZON] for i in idx])
    split = int(len(y) * 0.8)
    # gap of HORIZON rows so no training target overlaps the test period
    weights = _fit(x[: max(split - HORIZON, 1)], y[: max(split - HORIZON, 1)])
    mae = float(np.mean(np.abs(x[split:] @ weights - y[split:])))
    baseline = float(np.mean(np.abs(x[split:, 1] - y[split:])))
    prediction = float(np.array(_features(values, hours, len(values) - 1)) @ _fit(x, y))
    return {
        "aqi": int(round(min(500.0, max(0.0, prediction)))),
        "mae": round(mae, 1),
        "baseline_mae": round(baseline, 1),
        "beats_baseline": mae < baseline,
        "samples": len(y),
    }


def hourly_points(series: list[dict]) -> list[tuple[int, float]]:
    """Longest usable tail of [{t: 'YYYY-MM-DDTHH:..', aqi}] with gaps of up to 3 h filled."""
    from datetime import datetime

    out: list[tuple[int, float]] = []
    previous = None
    for p in series:
        if p["aqi"] is None:
            continue
        t = datetime.fromisoformat(p["t"].replace("Z", "+00:00"))
        gap = int((t - previous).total_seconds() // 3600) if previous else 1
        if gap > 3:
            out = []
        else:
            for k in range(gap - 1, 0, -1):
                out.append(((t.hour - k) % 24, out[-1][1]))
        out.append((t.hour, float(p["aqi"])))
        previous = t
    return out
