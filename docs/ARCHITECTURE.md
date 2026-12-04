# AirSense System Architecture

## Overview

AirSense follows a layered web application architecture integrating environmental data acquisition, machine learning inference, backend services, persistent storage and interactive visualization.

## Architecture Layers

### Presentation Layer

The React frontend provides an interactive dashboard for environmental monitoring, forecasting, prediction history, analytics, explainability and reporting.

### Application Layer

FastAPI exposes REST endpoints for authentication, environmental data retrieval, machine learning inference, historical records and operational monitoring.

### Machine Learning Layer

The system includes a demonstration AQI estimation model and a historical temporal XGBoost forecasting model.

The temporal model processes 75 engineered features to generate 24-hour AQI proxy forecasts.

### Data Acquisition Layer

OpenWeather APIs provide weather observations and pollutant concentrations, including PM2.5, PM10, CO, NO2, SO2 and O3.

### Database Layer

Neon PostgreSQL provides persistent storage through SQLAlchemy and Psycopg.

The application database contains seven principal tables:

- predictions
- temporal_forecasts
- monitoring_logs
- worker_heartbeat
- scheduled_monitoring_runs
- auth_sessions
- auth_rate_limits

### Automation Layer

Catalyst Cron invokes authenticated scheduler endpoints for six supported cities. The scheduled-run ledger supports duplicate prevention and operational monitoring.

### Security Layer

The application implements authenticated sessions, request rate limiting, trusted-origin checks, restricted database permissions and verified TLS connections.

### Deployment Layer

The React frontend and FastAPI backend are packaged in a unified Docker image and deployed using Zoho Catalyst AppSail.

GitHub Actions performs automated testing and release validation.

## Data Flow

Environmental APIs supply observations to the backend. The machine learning layer transforms those observations into AQI estimates and forecasts. Results are persisted in PostgreSQL and returned to the frontend through authenticated REST APIs.

## Recovery

Database archives can be restored into an isolated PostgreSQL environment. Authentication session records are intentionally excluded from application backups to prevent restoring old sessions.