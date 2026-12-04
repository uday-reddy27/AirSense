# AirSense Deployment Guide

## Deployment Platform

- Application hosting: Zoho Catalyst AppSail
- Cloud database: Neon PostgreSQL
- Container runtime: Docker
- Deployment environment: Development
- Automated monitoring: Catalyst Cron

## Local Deployment

Generate the required local configuration:

```bash
python setup_docker_secrets.py
```

Build and start the containers:

```bash
docker compose build backend frontend
docker compose up -d --wait --wait-timeout 300
```

Local dashboard: http://127.0.0.1:8080

## Cloud Environment Variables

The following configuration values are required:

| Variable | Purpose |
|---|---|
| DATABASE_URL | Restricted Neon PostgreSQL connection |
| OPENWEATHER_API_KEY | Environmental data retrieval |
| AIRSENSE_OPERATOR_PASSWORD | Dashboard authentication |
| AIRSENSE_ALLOWED_ORIGINS | Trusted HTTPS origin |
| AIRSENSE_SCHEDULER_ENABLED | Enable scheduled monitoring |
| AIRSENSE_SCHEDULER_TOKEN | Scheduler authentication |

Never store actual credential values in Git.

## Database Security

The application connects using the restricted airsense_runtime role.

The database owner account is reserved for administrative operations, migrations and backups.

Database connections require full TLS certificate and hostname verification and channel binding.

## Container Deployment

The unified application image combines the compiled React frontend with the FastAPI backend.

Deployment is performed from the configured Catalyst workspace using the existing AppSail service.

```bash
catalyst deploy
```

## Cloud Verification

Verify the application health and readiness endpoints:

- /health
- /ready

Execute the repository's frontend, cloud, scheduler and scheduler-health smoke tests.

## Scheduled Monitoring

Six authenticated hourly Cron jobs monitor Hyderabad, Delhi, Mumbai, Bengaluru, Chennai and Kolkata.

## Backup and Recovery

Create PostgreSQL custom-format logical backups using the administrative account.

Exclude authentication session data from the application backup.

Validate recovery by restoring the archive into an isolated PostgreSQL database.

Keep backups and credentials in secure storage outside Git.

## Rollback

Retain the previous working application image and validated environment configuration.

If deployment verification fails, restore the previous working configuration and image before resuming monitoring.

## Hosting Limitations

The application is hosted in a development environment subject to provider resource limits and availability. Continuous production-grade uptime is not guaranteed.