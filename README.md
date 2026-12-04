# AirSense — AI-Powered Air Quality Prediction & Monitoring System

AirSense is an end-to-end machine learning web application designed to monitor environmental conditions, analyze air quality and forecast future Air Quality Index (AQI) proxy values using historical environmental data and advanced machine learning techniques.

## Key Features

- Live weather and air pollution monitoring.
- Machine learning-based AQI estimation.
- 24-hour temporal air quality forecasting.
- Automated hourly monitoring across six Indian cities.
- Interactive dashboard with charts and analytics.
- Historical prediction storage and retrieval.
- Model explainability using TreeSHAP.
- CSV report generation.
- Secure operator authentication.
- Persistent PostgreSQL session management.
- Restricted database access with verified TLS.
- Docker-based application containerization.
- Automated CI/CD and security validation.
- Database backup and recovery.

## Supported Cities

Hyderabad, Delhi, Mumbai, Bengaluru, Chennai and Kolkata.

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React.js, JavaScript, Vite, Tailwind CSS, Recharts |
| Backend | Python, FastAPI, REST APIs |
| Machine Learning | XGBoost, Scikit-learn, Pandas, NumPy |
| Model Explainability | TreeSHAP |
| Database | PostgreSQL, SQLAlchemy, Psycopg |
| Environmental Data | OpenWeather APIs |
| Containerization | Docker, Docker Compose |
| Cloud Hosting | Zoho Catalyst AppSail |
| Cloud Database | Neon PostgreSQL |
| Automation | Catalyst Cron |
| CI/CD | GitHub Actions |
| Security Testing | Trivy, pip-audit, npm audit |

## Machine Learning Performance

The temporal forecasting model uses 75 engineered features and was developed using 38,923 historical hourly records across six Indian cities.

| Evaluation Metric | Historical Result |
|---|---:|
| Mean Absolute Error | 21.44 |
| Root Mean Squared Error | 33.55 |
| R² Score | 0.8416 |
| Persistence Baseline MAE | 23.41 |
| MAE Improvement Over Persistence | 8.44% |

These metrics represent historical evaluation results and do not guarantee equivalent performance under all future environmental conditions.

## System Workflow

1. Collect weather and air pollution observations from OpenWeather.
2. Validate and preprocess environmental measurements.
3. Generate temporal and environmental features.
4. Perform AQI estimation and 24-hour forecasting.
5. Store predictions and monitoring records in PostgreSQL.
6. Present results through the React dashboard.
7. Execute automated monitoring using Catalyst Cron.

## Local Execution

Requirements:

- Git
- Python 3.12
- Docker Desktop with Docker Compose
- Node.js for frontend development
- OpenWeather API key

Clone the repository using an authorized GitHub account:

```bash
git clone https://github.com/uday-reddy27/AirSense.git
```

Navigate to the project directory:

```bash
cd AirSense
```

Create the required local secrets using the repository's configuration utility:

```bash
python setup_docker_secrets.py
```

Build and start the application:

```bash
docker compose build backend frontend
docker compose up -d --wait --wait-timeout 300
```

Open the local dashboard:

http://127.0.0.1:8080

Keep all generated credentials private.

## Cloud Deployment

The application is deployed using Zoho Catalyst AppSail and Neon PostgreSQL.

Cloud architecture includes a unified React and FastAPI application container, persistent PostgreSQL storage, secure authentication and six automated hourly monitoring jobs.

Development deployment:

https://airsense.development.catalystappsail.in

Dashboard access requires authorized operator credentials.

## Security

AirSense implements:

- Server-side session authentication.
- Secure HttpOnly cookies.
- Request rate limiting.
- Trusted-origin validation.
- Restricted PostgreSQL runtime permissions.
- TLS certificate and hostname verification.
- Protected scheduler endpoints.
- Dependency and container vulnerability assessment.
- Database backup and restoration testing.

## Testing

The project includes unit tests, PostgreSQL integration tests, deployment smoke tests, model verification, security regression tests and automated release validation.

See `docs/TEST_REPORT.md` for evaluation details.

## Documentation

- [System Architecture](docs/ARCHITECTURE.md)
- [Deployment Guide](docs/DEPLOYMENT.md)
- [Model Evaluation](docs/MODEL_EVALUATION.md)
- [Test Report](docs/TEST_REPORT.md)
- [Limitations](docs/LIMITATIONS.md)

## Limitations

AirSense forecasts provider-derived AQI proxy values rather than independently validated official CPCB AQI measurements.

The manual estimation model uses synthetic demonstration data and must not be interpreted as a scientifically validated forecasting model.

The hosted development environment is subject to cloud resource limits, provider availability and cold-start behavior. Residual container security findings require consideration before unrestricted production deployment.

## Project Status

Completed academic and portfolio project, with a deployed application, trained forecasting model, persistent database, automated monitoring, security controls and CI/CD validation.