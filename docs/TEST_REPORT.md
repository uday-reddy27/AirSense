# AirSense Test Report

## Testing Scope

Testing covers the frontend, backend, machine learning pipeline, PostgreSQL integration, authentication, scheduler, deployment and database recovery.

## Test Categories

| Test Category | Verification |
|---|---|
| Backend regression | API behavior and application logic |
| Machine learning | Model loading and historical performance |
| PostgreSQL integration | Database operations and transactions |
| Authentication | Login, session validation and logout |
| Runtime role | Restricted database privileges |
| TLS regression | Client-side encryption verification |
| Scheduler | Authentication and duplicate prevention |
| Frontend smoke testing | Dashboard and compiled asset delivery |
| Cloud smoke testing | Deployed API functionality |
| Recovery testing | PostgreSQL backup restoration |
| CI/CD | Automated build, test and security gates |

## Historical Regression Baseline

The earlier regression suite contained 156 tests, including 19 opt-in PostgreSQL integration tests.

Eight additional runtime-verification regression tests were subsequently introduced.

The final observed test counts and workflow results should be recorded from the actual terminal output and GitHub Actions run.

## Security Assessment

Earlier security checks identified residual operating-system vulnerability findings in the container image.

The release enforcement policy checks fixable high and critical findings. Passing this policy does not establish that all vulnerabilities have been eliminated.

## Database Recovery

Recovery testing includes restoring a PostgreSQL archive into an isolated container and verifying table availability, record integrity and scheduler relationships.

Authentication session records are excluded from application backups.

## Acceptance Criteria

- Application readiness confirmed.
- Authentication and protected API access verified.
- Forecast generation and storage verified.
- Six-city monitoring verified.
- Restricted PostgreSQL access verified.
- Database restoration successful.
- Required GitHub Actions workflow gates passed.

## Conclusion

AirSense has undergone application, integration, security and recovery testing appropriate for its academic and portfolio project scope.

Final observed test evidence must be retained alongside the project release. Enterprise production-security certification is outside the scope of this project.