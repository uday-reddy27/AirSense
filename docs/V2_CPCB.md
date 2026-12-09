# AirSense V2.5: CPCB ground-station data

## Scope and provenance
Source: [CPCB via OGD](https://data.gov.in/resource/real-time-air-quality-index-various-locations), resource `3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69`. [Published example response](https://www.postman.com/postman/published-postman-templates/documentation/zqb7t3z/air-quality-monitor-india-for-flows?entity=request-33232-cca5f1fd-91de-4923-920d-32d1c94ad098). Obtain your own API key through the government portal. Verify access, terms and quota before running continuously. No government key is needed by the backend or browser. Never commit keys or put them into curl URLs in terminal history.

This snapshot resource reports min/max/average pollutant values, not verified hourly samples or composite AQI. `last_update` without an offset is interpreted as Indian Standard Time, a documented implementation assumption to verify against the live feed. Missing/invalid measurements remain null; unknown units remain unverified. No AQI calculation, conversion without explicit units, temporal resampling, coordinate guessing, or official city average. A six-hour freshness rule is an AirSense policy, not a CPCB guarantee. Station IDs are AirSense hashes of state/city/name, not official IDs; provider renames may create new identities. Coordinates are optional and must pass a broad geographical range check; markers are not a verified station catalogue.

## Windows local implementation
From `C:\air-quality-system\backend` with existing venv active:

```cmd
python -m app.cpcb_collect --probe --city Hyderabad
python -m unittest discover -s tests -p test_cpcb.py -v
python -m unittest discover -s tests -v
python -m app.cpcb_collect --migrate
python -m app.cpcb_collect --once --city Hyderabad
```

The probe requests the full bounded city snapshot and prints summary counts, never credentials or full URLs. It does not use the database. If migration fails because the local role cannot create tables, run `app/sql/004_cpcb_local.sql` in pgAdmin Query Tool connected to local `airsense_db` as the database owner, then rerun the collector. Do not run the fallback on Neon. Existing tables are untouched.

Once the first city is validated, `python -m app.cpcb_collect --once` collects all six existing cities. `python -m app.cpcb_collect --watch` collects sequentially then sleeps one hour; use `--city Hyderabad` to limit scope. One city is at most 1,500 rows and 20 pages of 100 requested records; six cities can require up to 120 requests per cycle. No retry storm: a provider error stops that cycle and retains previously saved snapshots; the watch process waits an hour. The actual provider quota is not verified. Do not run watch until confirmed. One PostgreSQL advisory lock prevents overlapping collectors using the same database. The collector is separate from the existing forecast worker. Stop watch with Ctrl+C. Migration/collector target local PostgreSQL using the existing local configuration prompts; do not use cloud runtime credentials.

## Public endpoints
- GET `/api/cpcb/cities`
- GET `/api/cpcb/latest?city=Hyderabad`
- GET `/api/cpcb/history?city=Hyderabad&station_id=<64-character station ID>&pollutant=PM2.5&limit=100`

Read-only, exact public route allowlist. Latest and history share a 30/minute public rate bucket plus the existing global public limit. API calls do not contact OGD. Latest returns explicit `not-configured`, `no-snapshot`, or `available` status; availability alone does not certify freshness. History stores at most 72 hours and 20,000 records per city; cleanup runs on successful collection, and history reads also enforce the 72-hour cutoff. Latest snapshot persists on failure with per-record stale labels. Storage cap is an application policy, not a verified cloud quota.

Start the existing backend and worker using V2.2 settings. Rebuild the frontend (`npm ci`, `npm run build`, `npm run dev`). Open CPCB stations; select station, pollutant, and history; check source links, timestamps, unknown units, and stale flags. The map only renders if provider coordinates exist; OpenWeather comparison is optional and does not compare unknown-unit or stale CPCB readings numerically. Existing forecast is unchanged and not trained on CPCB.

Run from repository root:

```cmd
python scripts\cpcb_smoke.py http://127.0.0.1:8000 --city Hyderabad
python scripts\public_smoke.py http://127.0.0.1:8000 --origin http://localhost:5173
python scripts\cache_smoke.py http://127.0.0.1:8000 --origin http://localhost:5173
```

## Testing and deployment boundary
CI already discovers new backend tests; mocked HTTP and SQLite integration tests need no secrets. Live data.gov.in credentials, PostgreSQL runtime integration, browser and Vite tests must be verified locally. This release does not change the cloud schedule, runtime role, or database; cloud API reports not-configured until a separately reviewed migration and collection mechanism are deployed. No paid dependencies added. Satellite integration and AQI calculation remain later phases; raw OGD records alone cannot prove correct averaging periods or completeness.
