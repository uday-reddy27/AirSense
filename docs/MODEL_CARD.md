# AirSense — Advanced Forecasting Model Card

## Model Details

| Property | Description |
|---|---|
| Model name | AirSense Temporal Forecast Model |
| Algorithm | Residual XGBoost |
| Task | Regression |
| Forecast horizon | 24 hours |
| Input features | 75 |
| Output | Estimated AQI proxy, clipped to 0–500 |
| Model artifact | aqi_temporal.joblib |
| Evaluation artifact | aqi_temporal.json |
| Explainability artifact | aqi_temporal_shap.json |

## Intended Use

The model is intended for experimental environmental
forecasting, historical pollution pattern analysis
and comparative air quality research.

It supports city-level prediction for Hyderabad,
Delhi, Mumbai, Bengaluru, Chennai and Kolkata.

## Training Data

The historical dataset combines provider-derived
pollution observations and weather estimates.

| Dataset | Records |
|---|---:|
| Historical 2025 dataset | 50,292 |
| January–October 2026 dataset | 38,923 |
| Combined records | 89,215 |

Historical pollution data was collected from OpenWeather.

Historical meteorological data was obtained using
Open-Meteo archive data.

The data was aligned to hourly UTC timestamps.

## Environmental Features

The model uses the following six pollutant variables:

- PM2.5
- PM10
- Nitrogen dioxide
- Sulfur dioxide
- Carbon monoxide
- Ozone

The meteorological variables include:

- Temperature
- Relative humidity
- Wind speed
- Atmospheric pressure

## Temporal Feature Engineering

| Feature group | Count |
|---|---:|
| Original environmental inputs | 10 |
| Current AQI proxy | 1 |
| Historical lag features | 28 |
| Rolling statistics | 28 |
| AQI change features | 4 |
| Cyclical temporal features | 4 |
| Total | 75 |

Lag features use previous environmental values.

Rolling statistics describe recent environmental
patterns.

Cyclical features represent hour-of-day and
month-of-year periodicity.

## Forecasting Method

The target is the AQI proxy 24 hours after the
environmental input timestamp.

The model learns the residual difference between
the future AQI proxy and the current AQI proxy.

The final prediction is obtained by adding the
weighted residual prediction to the current
AQI proxy and clipping the result to 0–500.

The selected residual blend weight was 1.0.

## Evaluation Methodology

Chronological data splitting was used instead of
random splitting to reduce temporal leakage.

Training and validation boundaries account for
the 24-hour forecast horizon.

A persistence baseline assumes that the future
AQI proxy equals the current AQI proxy.

Reported historical split sizes:

| Split | Records |
|---|---:|
| Training | 68,890 |
| Validation | 7,212 |
| Testing | 7,115 |

The final test period corresponds to the
September–October 2026 evaluation window,
subject to exact forecast target availability.

## Historical Evaluation Results

| Metric | Residual XGBoost | Persistence |
|---|---:|---:|
| MAE | 21.4366 | 23.4138 |
| RMSE | 33.5547 | Refer to model report |
| R-squared | 0.8416 | Refer to model report |

The residual model reduced test MAE by
approximately 8.44% relative to persistence.

R-squared describes explained variance on the
historical evaluation dataset. It is not a
classification accuracy percentage.

## Model Explainability

Native XGBoost TreeSHAP is used to estimate
feature contributions to the residual model.

The generated explanation report records:

- Historical sample counts.
- Sample date range.
- Model version.
- Feature contribution rankings.
- SHAP additivity verification error.

Mean absolute SHAP contributions summarize
model behavior on the selected historical sample.

They do not establish causality.

They also do not include the separate
persistence term, output clipping or rounding.

## Operational Evaluation

After deployment, predictions can be matched
against later saved AQI proxy inputs.

Operational metrics include:

- Mean absolute error.
- Root mean squared error.
- Persistence baseline MAE.
- Relative MAE improvement.
- Number of matched outcomes.
- Number of missing and pending outcomes.

Only exact timestamp and model-version matches
are included in operational error calculations.

## Limitations

- The target is a provider-derived six-pollutant
  AQI proxy, not official CPCB station AQI.
- Forecasting is limited to the six trained cities.
- Historical archive weather and live weather
  estimates may differ in their characteristics.
- Performance may degrade under distribution shift.
- Missing environmental history may prevent inference.
- Historical performance does not guarantee
  future operational performance.
- Independent regulatory station validation
  has not yet been completed.
- Small operational evaluation samples may
  produce unstable performance estimates.

## Model Maintenance

When retraining or replacing the model:

1. Preserve previous model artifacts.
2. Maintain chronological evaluation boundaries.
3. Compare against the persistence baseline.
4. Verify feature schema compatibility.
5. Evaluate city-specific performance.
6. Generate a new TreeSHAP report.
7. Run all automated tests.
8. Rebuild the backend and worker images.
9. Preserve model-version separation in analytics.

## Responsible Use

AirSense provides experimental environmental
forecasting information.

It is not a medical device, official government
air quality monitoring service or substitute
for regulatory environmental guidance.