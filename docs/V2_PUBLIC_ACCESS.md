# AirSense V2.1 — Public dashboard access

Base: commit `659ae13`, branch `airsense-v2`. This is a targeted replacement package, not a standalone repository. Existing model artifacts, Docker Compose, database migrations, scheduler, and dependency lockfiles must be retained.

## Access mode

`AIRSENSE_PUBLIC_ACCESS=on` enables the public dashboard, with `AIRSENSE_SECURITY=on` still required. Default is `off` for backward compatibility and rollback. The flag is evaluated at application startup. For the cloud deployment, configure it in AppSail's backend environment; do not put secrets into the frontend or Git. Keep the existing operator password, HTTPS origin, PostgreSQL TLS configuration, and scheduler token. The operator password remains necessary for restricted APIs, not for visitors. No database migration is needed for this package.

In public mode, the frontend bypasses the login screen after the public access status is received. No session is created for visitors. The dashboard uses an explicit method/path allowlist. Legacy manual prediction history, direct generation, raw operational diagnostics, scheduler endpoints and API documentation remain private. Public manual predictions return `id: null` and `persisted: false`; the handler does not call the prediction database write function. The public forecast request reads the existing fresh cache and returns 404 when unavailable. The scheduler continues to generate and save forecasts. Public monitoring messages are normalized; the raw legacy monitoring UI remains private. Public mode does not change database roles or scheduler authentication.

Public budgets (requests/minute): general 240, live observations 12, manual inference 30, cached forecast 60, analytics summary/export combined 20. Cloud budgets use existing persistent global buckets (not per visitor), with distinct names from operator traffic. The limits are initial conservative settings, not a guarantee against abuse or provider daily quota exhaustion. Local nonpersistent security uses its existing connection-peer limiter. Trusted origin checks, body limits, secure headers and fail-closed database behavior remain enabled. In a public cloud rollout, review provider quota and traffic before expanding limits. The public UI is not a license grant; choose an open-source license separately if desired.

## Local testing (Windows Command Prompt)

Run tests with the public setting OFF, because the new test suite independently toggles it.

```cmd
cd /d C:\air-quality-system\backend
set AIRSENSE_PUBLIC_ACCESS=off
python -m unittest discover -s tests -p test_public_access.py -v
python -m unittest discover -s tests -v
cd ..\frontend
npm ci
npm run build
```

To test with the existing secure local runtime (requires the existing configured PostgreSQL and trained model files), start it in a separate terminal:

```cmd
cd /d C:\air-quality-system\backend
set AIRSENSE_PUBLIC_ACCESS=on
python -m app.run_secure
```

Enter the existing startup secrets when requested by the runtime. Visitors do not enter them. In a second terminal:

```cmd
cd /d C:\air-quality-system\frontend
npm run dev
```

Open `http://localhost:5173` in a private window. Use the repository's existing Vite proxy settings. From a third terminal:

```cmd
cd /d C:\air-quality-system
python scripts\public_smoke.py http://127.0.0.1:8000 --origin http://localhost:5173
```

If using Docker Compose instead of the existing local secure runtime, pass the new environment variable through to the backend service only. The supplied archive did not contain compose.yaml, so this package intentionally does not modify it. Keep the existing compose security smoke in private mode. CI triggers now include `airsense-v2` and the existing unittest discovery will run the public policy tests.

## Cloud smoke (after successful CI and deployment)

Deploy the new validated image using your existing Catalyst release process, enable `AIRSENSE_PUBLIC_ACCESS=on`, and run:

```cmd
python scripts\public_smoke.py https://YOUR-EXACT-APPSAIL-HOST --cloud
```

Use the actual AppSail origin and no trailing path. Browser test all eight pages. The old `cloud_smoke.py` asserts that public model routes require authentication; keep it for private-mode validation. Scheduler health smoke remains operator-authenticated. Do not publish until both public and existing security tests pass. Roll back by setting `AIRSENSE_PUBLIC_ACCESS=off` and restarting the backend; this restores the previous UI gate and endpoint behavior without a schema migration.

## Validation scope

39 targeted tests passed in the isolated source review environment (9 new public tests + 12 cloud security + 10 cloud runtime + 8 existing security/operations). Python compilation passed. The upload omitted dependency lockfiles, compose.yaml, Vite configuration, model artifacts and live credentials. Full frontend build, full CI, real PostgreSQL integration, provider access, and deployed browser smoke must be verified on the user's repository and infrastructure.
