# AirSense Security Policy

## Project Status

AirSense is an experimental environmental
intelligence application.

Its current security architecture is intended for
a single-operator installation.

## Supported Deployment

The maintained local deployment uses:

- Docker Compose.
- Private container networking.
- PostgreSQL.
- Nginx reverse proxy.
- Authenticated FastAPI endpoints.

Public cloud exposure requires additional
deployment security configuration.

## Credential Management

Never commit or disclose:

- OpenWeather API keys.
- PostgreSQL passwords.
- AirSense operator passwords.
- GitHub access tokens.
- AWS access keys.
- SSH private keys.
- Docker secret files.
- Operational database backups.

Local Docker credentials are stored in the
ignored secrets directory.

## Security Controls

The application implements:

- Password hashing.
- Server-side authentication sessions.
- HttpOnly session cookies.
- SameSite cookie protection.
- Trusted-origin verification.
- API rate limiting.
- Request-size restrictions.
- Browser security response headers.
- Database forecast uniqueness.
- PostgreSQL advisory locks.

## Dependency Management

Python dependencies are checked using pip-audit.

JavaScript dependencies are checked using npm audit.

GitHub Actions validates application builds and tests.

Updates to scientific Python libraries require
model compatibility and prediction regression tests.

## Model Artifact Safety

Joblib artifacts must only be loaded from
trusted and authorized sources.

Untrusted serialized Python models may execute
arbitrary code when loaded.

## Reporting Vulnerabilities

Report potential vulnerabilities privately to
the repository maintainer.

Use GitHub's private vulnerability reporting
feature if it is available and enabled.

Do not publish working credentials, private
database contents or exploit details in public issues.

## Incident Response

If a credential is exposed:

1. Revoke or rotate the affected credential.
2. Review unauthorized usage.
3. Remove the credential from current source files.
4. Review repository history for previous exposure.
5. Update secure runtime configuration.
6. Restart affected services.
7. Verify authentication and application functionality.

Deleting a secret from the latest commit does not
remove it from previous Git history.

## Deployment Requirements

Before public deployment:

- Configure HTTPS.
- Enable Secure session cookies.
- Restrict database network access.
- Configure trusted production origins.
- Use cloud-managed credentials where appropriate.
- Review host and container security.
- Configure backups and recovery procedures.
- Review monitoring and alerting.
- Validate all authentication boundaries.

## Limitations

In-memory authentication sessions and rate-limit
counters are not designed for horizontally scaled
multi-instance authentication.

The current application should not be represented
as a fully security-certified production service.