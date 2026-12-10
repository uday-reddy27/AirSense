# V2.10.2 — Cloud smoke diagnostics

Test-only correction for the existing AirSense V2.10.1 deployment. No application source, database, Dockerfile, or service configuration is changed by this overlay.

The public smoke test previously rejected every Set-Cookie header. Catalyst responses observed on the original domain contain `zalb_` followed by ten alphanumeric characters and `ZD_CSRF_TOKEN`. In cloud mode only, allow these observed infrastructure cookie names, and reject `airsense_session`, unknown cookies, malformed or combined fields. Inspect all separate Set-Cookie headers, never print their values. Local mode remains strict. Existing anonymous access, private-route, origin, security-header and prediction-persistence assertions are retained.

The environmental smoke test now prints only exact recognized application error details and numeric Retry-After intervals. Unknown bodies are not printed. HTTP failures still fail the test. No provider limits or retry policies are changed.

Run from repository root (active virtual environment):

```
python -m unittest discover -s scripts -p test_cloud_smoke_diagnostics.py -v
python scripts/public_smoke.py https://airsense.development.catalystappsail.in --origin https://airsense.development.catalystappsail.in --cloud
python scripts/environment_cloud_smoke.py https://airsense.development.catalystappsail.in --satellite
python scripts/environment_cloud_smoke.py https://airsense.development.catalystappsail.in --openaq
```

Run separate optional provider checks and respect Retry-After intervals. Satellite requires `AIRSENSE_CLOUD_SATELLITE=on` on the original `airsense-probe` service, shared storage readiness, and a usable prepared snapshot. A configured OpenAQ status is not proof of live upstream access. Do not create or rename any AppSail service. No rebuild or redeploy is needed for these local scripts. Actual cloud checks remain to be run by the operator.
