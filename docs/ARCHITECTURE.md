# AirSense — System Architecture

## 1. Architectural Overview

AirSense is a containerized full-stack environmental
intelligence application.

It uses a service-oriented architecture with four
independently managed runtime services:

1. React and Nginx frontend.
2. FastAPI and machine learning backend.
3. PostgreSQL database.
4. Automatic monitoring worker.

The backend and worker share the same application
image and trained model artifacts.

## 2. Container Architecture

```mermaid
flowchart LR
    B[Browser] -->|HTTP 8080| N[Nginx Frontend]
    N -->|Private REST API| F[FastAPI Backend]
    F --> P[(PostgreSQL)]
    W[Monitoring Worker] --> P
    W --> M[Temporal ML Inference]
    F --> M
    M --> O[OpenWeather]
    M --> E[Open-Meteo]
    P --> V[(Persistent Docker Volume)]
```

Only the frontend port is published on the host.

The backend and database communicate using Docker's
private application network.

## 3. Environmental Data Flow

```mermaid
flowchart TD
    A[Environmental Data Providers]
    A --> B[Pollution and Weather Collection]
    B --> C[Timestamp Alignment]
    C --> D[Validation and Missing Data Handling]
    D --> E[AQI Proxy Calculation]
    E --> F[75-Feature Engineering]
    F --> G[Residual XGBoost Inference]
    G --> H[Forecast Validation]
    H --> I[PostgreSQL Forecast Storage]
    I --> J[Dashboard and Analytics]
```

The model uses recent hourly environmental history
to construct the same feature schema used in training.

Missing or stale inputs can prevent forecast generation.

The system does not fabricate missing live observations.

## 4. Backend Modules

| Module | Responsibility |
|---|---|
| main.py | Application and REST API integration |
| model.py | Original experimental ML model |
| weather.py | Live environmental observations |
| historical.py | Historical data collection |
| train_historical.py | Historical model comparison |
| train_temporal.py | Advanced residual model training |
| temporal.py | Temporal forecast generation |
| forecast_store.py | Forecast persistence and versioning |
| database.py | Database access |
| monitoring.py | Monitoring cycles and execution logs |
| worker_runtime.py | Hourly scheduling and heartbeat |
| operations.py | Forecast cache and advisory locks |
| analytics.py | Historical statistics and reporting |
| explain_temporal.py | TreeSHAP computation |
| security.py | Authentication and API protections |
| container_runtime.py | Docker service startup |

## 5. Frontend Architecture

The React frontend presents eight application pages.

The main application manages navigation and
communication with FastAPI.

Specialized components provide geographical
visualization, monitoring, analytics and authentication.

Recharts provides analytical chart rendering.

React Leaflet provides interactive city-marker maps.

Nginx serves the compiled frontend and proxies API
requests through the same browser origin.

## 6. Database Design

```mermaid
erDiagram
    TEMPORAL_FORECASTS ||--o{ MONITORING_LOGS : references

    PREDICTIONS {
        int id PK
        string city
        datetime created_at
        datetime target_at
        float aqi
        string category
        json measurements
    }

    TEMPORAL_FORECASTS {
        int id PK
        string city
        string observed_at
        string model_version
        datetime created_at
        json payload
    }

    MONITORING_LOGS {
        int id PK
        string city
        datetime started_at
        datetime finished_at
        string status
        string message
        int forecast_id FK
    }

    WORKER_HEARTBEAT {
        int id PK
        datetime updated_at
        json payload
    }
```

The diagram presents the core logical fields.

The Python SQLAlchemy models remain the authoritative
database schema definitions.

### Forecast Uniqueness

Advanced forecasts are protected by a unique constraint
on city, observation timestamp and model version.

### Monitoring Relationship

Monitoring logs reference saved temporal forecast
records when a forecast is successfully stored or reused.

Failed attempts may have no forecast reference.

### Worker Heartbeat

The heartbeat table stores the most recent worker
state and execution progress in a single record.

## 7. Automatic Monitoring

The monitoring worker executes an initial cycle
and then runs hourly at minute 10 UTC.

Each cycle processes the six supported cities.

The worker:

- Checks eligible cached forecasts.
- Collects environmental history if required.
- Generates temporal features.
- Runs the trained forecasting model.
- Saves or reuses a forecast.
- Records monitoring execution status.

PostgreSQL advisory locks prevent cooperating
worker instances and API processes from performing
overlapping forecast operations for the same city.

## 8. Authentication and Security

AirSense uses a single-operator authentication model.

Security controls include:

- PBKDF2 password hashing.
- Cryptographically random session identifiers.
- HttpOnly and SameSite session cookies.
- Trusted-origin verification.
- Rate limiting.
- Request-body size validation.
- Sanitized application error responses.
- Browser security headers.
- Private container networking.

The local installation uses HTTP on the loopback
interface. Public deployment requires HTTPS.

## 9. Analytics and Model Evaluation

Operational forecast evaluation matches predictions
against later saved AQI proxy records using exact
timestamps and matching model versions.

Unmatched records are excluded from error metrics.

Historical model evaluation and operational
evaluation are presented separately.

TreeSHAP explains the residual model's historical
feature contributions rather than claiming causal
effects or live station-level explanations.

## 10. Continuous Integration

The GitHub Actions workflow performs:

- Repository safety checks.
- Backend and frontend Docker builds.
- Automated backend unit tests.
- Model artifact loading.
- PostgreSQL integration testing.
- Authentication and logout verification.
- CSV and explainability API checks.
- Python and npm dependency audits.

Production credentials are not used in CI.

## 11. Known Architectural Constraints

- Authentication sessions are process-local.
- Rate-limit counters are process-local.
- The backend uses one FastAPI worker process.
- Local database secrets are stored in private files.
- Missing worker heartbeats do not automatically
  restart an otherwise running unhealthy container.
- Provider-derived AQI requires independent validation.
- Cloud deployment and HTTPS are pending.