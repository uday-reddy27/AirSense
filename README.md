# AirSense — AI-Powered Air Quality Prediction & Monitoring System

![Python](https://img.shields.io/badge/Python-3.12-blue)
![React](https://img.shields.io/badge/React-Frontend-61DAFB)
![FastAPI](https://img.shields.io/badge/FastAPI-REST_API-009688)
![XGBoost](https://img.shields.io/badge/XGBoost-Residual_Learning-orange)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18-336791)
![Docker](https://img.shields.io/badge/Docker-Containerized-2496ED)

## Overview

AirSense is a full-stack, AI-powered environmental
intelligence platform designed to monitor air pollution,
analyze environmental conditions and predict a
provider-derived Air Quality Index (AQI) proxy
24 hours into the future.

The system integrates real-time environmental APIs,
historical pollution and meteorological data,
advanced machine learning, geographical visualization,
automatic monitoring and analytical reporting.

The primary forecasting engine uses Residual XGBoost
with 75 environmental and temporal features.

## Problem Statement

Air pollution is a significant environmental challenge.
Current air quality monitoring alone provides limited
information about future pollution conditions.

AirSense addresses this limitation by combining
historical environmental patterns and recent
pollution observations to generate predictive
air quality insights.

## Objectives

- Collect and process environmental data.
- Predict a 24-hour AQI proxy using machine learning.
- Compare forecasts against a persistence baseline.
- Monitor supported cities automatically.
- Visualize geographical air quality patterns.
- Store and analyze historical predictions.
- Evaluate operational forecast performance.
- Explain model behavior using TreeSHAP.
- Provide a secure, containerized application.

## Key Features

### Environmental Monitoring

- Live pollution and weather information.
- OpenWeather API integration.
- Open-Meteo historical and recent weather integration.
- Six supported forecasting cities.

### Advanced Machine Learning

- Residual XGBoost forecasting.
- 75 engineered features.
- Historical lag features.
- Rolling statistical features.
- Cyclical temporal features.
- Chronological model evaluation.
- Persistence baseline comparison.
- Native XGBoost TreeSHAP explainability.

### Dashboard

The application contains eight integrated workspaces:

1. Overview
2. Predict AQI
3. Temporal forecast
4. Pollution map
5. Monitoring and alerts
6. Advanced analytics
7. History
8. Model insights

### Automatic Monitoring

- Hourly forecasting for six cities.
- PostgreSQL prediction storage.
- Duplicate forecast protection.
- Forecast-based AQI threshold alerts.
- Monitoring execution history.
- Worker heartbeat and progress tracking.

### Advanced Analytics

- Historical date-range filtering.
- Daily AQI proxy trends.
- Pollutant concentration analysis.
- City-wise statistical comparison.
- Forecast-versus-outcome matching.
- Operational MAE and RMSE.
- Monitoring success-rate analysis.
- CSV export and printable reports.

### Security and Performance

- Single-operator authentication.
- Password hashing.
- Expiring HttpOnly sessions.
- Trusted-origin validation.
- API rate limiting.
- Request body size limits.
- Forecast caching.
- PostgreSQL advisory locks.
- Browser security headers.

## Supported Cities

| City | State or territory |
|---|---|
| Hyderabad | Telangana |
| Delhi | National Capital Territory of Delhi |
| Mumbai | Maharashtra |
| Bengaluru | Karnataka |
| Chennai | Tamil Nadu |
| Kolkata | West Bengal |

## Technology Stack

| Layer | Technology |
|---|---|
| Languages | Python, JavaScript |
| Frontend | React.js, Vite, Tailwind CSS |
| Backend | FastAPI, Uvicorn |
| Machine learning | XGBoost, Scikit-learn |
| Data processing | Pandas, NumPy |
| Explainability | TreeSHAP |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Database driver | Psycopg |
| Charts | Recharts |
| Maps | Leaflet, React Leaflet, OpenStreetMap |
| Environmental APIs | OpenWeather, Open-Meteo |
| Reverse proxy | Nginx |
| Containerization | Docker, Docker Compose |
| Version control | Git, GitHub |
| Continuous integration | GitHub Actions |
| Planned cloud platform | AWS |

## System Architecture

```mermaid
flowchart TD
    U[User Browser] --> N[Nginx]
    N --> R[React Dashboard]
    N --> F[FastAPI REST Services]

    F --> S[Authentication and Security]
    F --> C[Forecast Cache]
    F --> M[Residual XGBoost Model]
    F --> P[(PostgreSQL)]

    W[Automatic Monitoring Worker] --> M
    W --> P

    O[OpenWeather] --> M
    E[Open-Meteo] --> M

    P --> A[Analytics and Reporting]
    A --> F
```

## Machine Learning Methodology

The advanced model predicts the future change in the
AQI proxy rather than predicting the full index directly.

The residual model uses:

- Six pollutant concentrations.
- Four meteorological measurements.
- Current AQI proxy.
- Historical pollution and AQI lag features.
- Rolling means and standard deviations.
- AQI change features.
- Hour and month cyclical features.

The target is the AQI proxy exactly 24 hours after
the environmental input timestamp.

The final forecast combines the current AQI proxy
with the learned residual correction.

## Historical Model Evaluation

| Metric | Value |
|---|---:|
| Combined historical records | 89,215 |
| Engineered model features | 75 |
| Forecast horizon | 24 hours |
| Test MAE | 21.4366 |
| Test RMSE | 33.5547 |
| Test R-squared | 0.8416 |
| Persistence MAE | 23.4138 |
| MAE improvement over persistence | 8.44% |

These metrics are from a chronological historical
holdout evaluation against a provider-derived
AQI proxy. They are not official station-based
AQI accuracy measurements.

## Project Structure

```text
AirSense/
├── .github/
│   ├── workflows/
│   │   └── ci.yml
│   └── dependabot.yml
├── backend/
│   ├── app/
│   ├── models/
│   ├── tests/
│   ├── requirements.txt
│   ├── model-constraints.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   ├── package.json
│   ├── package-lock.json
│   ├── nginx.conf
│   └── Dockerfile
├── docker/
│   └── init-db.sh
├── docs/
│   ├── ARCHITECTURE.md
│   └── MODEL_CARD.md
├── scripts/
│   ├── check_repository.py
│   ├── ci_prepare.py
│   └── smoke_test.py
├── compose.yaml
├── setup_docker_secrets.py
├── SECURITY.md
└── README.md
```

## Getting Started

### Prerequisites

- Docker Desktop with Linux containers.
- Docker Compose.
- Python 3.12.
- Git.
- A valid OpenWeather API key.
- Sufficient memory and storage for ML container images.

### 1. Clone the Repository

Clone the authorized AirSense repository using
GitHub's HTTPS or SSH clone URL.

### 2. Configure the Python Environment

Windows CMD:

```cmd
cd backend
py -3.12 -m venv .venv
.venv\Scripts\activate.bat

python -m pip install -r requirements.txt -c model-constraints.txt

cd ..
```

### 3. Generate Local Docker Credentials

```cmd
python setup_docker_secrets.py
```

Enter your OpenWeather API key and operator password
when prompted.

Never commit the generated secrets directory.

### 4. Build the Application

```cmd
docker compose build backend frontend
```

### 5. Start AirSense

```cmd
docker compose up -d --wait --wait-timeout 300
```

### 6. Access the Application

Open:

http://127.0.0.1:8080/

Sign in using the operator password configured
during secret generation.

## API Documentation

Interactive Swagger documentation is available at:

http://127.0.0.1:8080/docs

Most endpoints require an authenticated session.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/health | Application health |
| GET | /api/auth/status | Session status |
| POST | /api/auth/login | Operator authentication |
| POST | /api/auth/logout | Session termination |
| GET | /api/cities | Supported cities |
| GET | /api/observations | Current environmental data |
| POST | /api/predict | Experimental manual prediction |
| POST | /api/temporal/run | Advanced saved forecast |
| GET | /api/temporal/model | Advanced model report |
| GET | /api/temporal/history | Forecast history |
| GET | /api/monitoring/status | Monitoring execution status |
| GET | /api/monitoring/logs | Monitoring execution logs |
| GET | /api/monitoring/alerts | Forecast-based alerts |
| GET | /api/analytics/summary | Historical analytics |
| GET | /api/analytics/export | CSV reporting |
| GET | /api/analytics/explanation | TreeSHAP report |
| GET | /api/ops/worker | Worker health |

Mutating HTTP requests require a trusted Origin header.

## Database Architecture

AirSense uses four primary PostgreSQL tables:

- predictions
- temporal_forecasts
- monitoring_logs
- worker_heartbeat

Database storage is maintained in a persistent
Docker volume.

Never remove the database volume without a verified
backup and an explicit intention to delete the data.

## Testing

Run the automated backend tests:

```cmd
docker compose run --rm --no-deps -e DATABASE_URL=sqlite:////tmp/airsense-test.db -e DATA_MODE=demo -e AIRSENSE_SECURITY=off -e AIRSENSE_SECURE_COOKIE=false backend python -m unittest discover -s tests -v
```

Run read-only integration checks against the
local Docker application:

```cmd
python scripts/smoke_test.py
```

GitHub Actions additionally validates fresh PostgreSQL
database writes, model loading, authentication,
Docker builds and dependency security.

## Docker Management

```cmd
docker compose ps

docker compose logs -f backend worker

docker compose stop

docker compose up -d
```

## Data and Model Limitations

AirSense forecasts an experimental AQI proxy derived
from available provider data.

It is not an official government AQI reporting system.

Historical test performance does not guarantee
future forecast performance.

Independent validation against regulatory monitoring
stations remains necessary.

The original manual prediction model uses synthetic
training data and is provided for experimental use.

The geographical map uses city-center markers,
not station-level measurements or an interpolated
pollution heatmap.

Historical training datasets and operational database
backups are intentionally excluded from the repository.

## Deployment Status

- Local development: Implemented.
- PostgreSQL integration: Implemented.
- Docker deployment: Implemented and locally tested.
- GitHub continuous integration: Configured.
- AWS cloud deployment: Planned.

## Additional Documentation

- [System Architecture](docs/ARCHITECTURE.md)
- [Machine Learning Model Card](docs/MODEL_CARD.md)
- [Security Policy](SECURITY.md)

## Acknowledgements

- OpenWeather
- Open-Meteo
- OpenStreetMap contributors
- XGBoost
- Scikit-learn
- FastAPI
- React
- PostgreSQL
- Docker

## Disclaimer

AirSense is an experimental environmental intelligence
project. It must not be used as a replacement for
official air quality information or professional
public-health guidance.