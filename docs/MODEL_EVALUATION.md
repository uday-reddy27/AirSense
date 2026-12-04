# AirSense Machine Learning Evaluation

## Objective

Predict future AQI proxy values using historical environmental observations and temporal feature engineering.

## Historical Dataset

The collected historical dataset contains 38,923 usable hourly records across six Indian cities.

## Model

The temporal forecasting implementation uses XGBoost with 75 engineered features and a persistence-based residual forecasting approach.

## Historical Evaluation Results

| Metric | Result |
|---|---:|
| Model MAE | 21.4366 |
| Model RMSE | 33.5547 |
| R² | 0.8416432 |
| Persistence MAE | 23.4138 |
| Relative MAE improvement | 8.44% |

## Evaluation Interpretation

Mean Absolute Error measures the average absolute prediction error.

Root Mean Squared Error places greater weight on larger prediction errors.

The R² score describes the proportion of variation explained by the model within the evaluated dataset.

The temporal model achieved lower historical MAE than the persistence baseline.

## Model Explainability

TreeSHAP is used to examine feature contributions to model predictions.

Feature contribution values support interpretation but do not establish causal relationships between environmental variables and air quality.

## Scientific Limitations

The model predicts provider-derived AQI proxy values. Independent validation against official regulatory monitoring stations has not been established.

The manual AQI estimation model uses synthetic demonstration data and is distinct from the historical temporal forecasting model.

Historical evaluation results should not be interpreted as guaranteed live forecasting accuracy.

## Future Evaluation

Compare matured forecasts with subsequently observed AQI proxy values and independent monitoring-station measurements when suitable data becomes available.