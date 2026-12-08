# AirSense V2.2 — Provider cache and quota protection

Base: `95a1860` / `3c75fff` reconstructed from the uploaded V2 source archive and both previous patches. No model retraining, dependency additions, paid services or visitor authentication changes.

## Behavior

- Live observations cache the validated response for five minutes. Normalized city names (case and whitespace around commas) share a key. Geocoding is cached for 24 hours for dashboard lookups. No alias equivalence is assumed between a bare city and a city with country code.
- Cache hits retain the original provider observation timestamp. `cache_status` is `provider`, `fresh-cache` or `stale-cache`; `cache_age_seconds` is time since retrieval, not age of the sensor measurement. Demo responses remain unchanged.
- During transient provider/network/quota failures, a prior response can be served for at most 30 minutes from retrieval. No fallback on access-denied or unknown-city errors. The dashboard displays a stale notice. Legacy authenticated monitoring refuses to save a prediction from stale-cache data.
- Identical concurrent observation requests are coalesced per serving event loop. The PostgreSQL store is shared across processes and restarts, but concurrent cold misses on separate instances can still duplicate requests. The shared quota counts these requests too.
- Each upstream OpenWeather runtime attempt, including retry attempts, consumes budget. Defaults are 30 attempts per rolling 60 seconds and 900 per UTC calendar day across PostgreSQL-backed processes. Observation calls can consume at most the first 18 attempts of the rolling-minute budget and the first 600 of the daily budget; the rest remains available to runtime forecasting calls. These are conservative application limits, **not a statement of the OpenWeather account entitlement**. The quota applies to this runtime only, not offline training/history collection, Open-Meteo, or other applications using the same key. UTC day boundaries are not a rolling 24-hour limit.
- HTTP 429 triggers a shared cooldown (at least 60 seconds, honoring Retry-After if parseable); no retry. Network/5xx/408/invalid JSON can retry once. All upstream errors are sanitized. A missing or unavailable PostgreSQL cache fails closed; it does not silently switch to unmetered provider calls.
- PostgreSQL uses 2,048 hashed cache slots, collisions replace the old key safely, payloads are size-limited, and one budget row is locked transactionally. It requires two new tables. No runtime DDL or DELETE grant is needed. Process-local memory mode is bounded too, but it resets at restart and does not share quota across worker/API processes.
- The existing public request limits (12 observation requests/minute, etc.) are intentionally unchanged until load tests. The metrics endpoint `/api/ops/provider-cache` is operator-only when security is enabled. Counters are per process and reset on restart; they do not disclose credentials or cities. Shared storage and global request budget are distinct from metrics.

## Configuration

| Environment variable | Default | Allowed |
|---|---|---|
| AIRSENSE_PROVIDER_CACHE | memory | memory / postgres |
| AIRSENSE_OBSERVATION_TTL | 300 | 30–3600 seconds |
| AIRSENSE_OBSERVATION_STALE_MAX | 1800 | TTL–7200 seconds |
| AIRSENSE_GEOCODING_TTL | 86400 | 300–604800 seconds |
| AIRSENSE_PROVIDER_RPM | 30 | 3–120 attempts |
| AIRSENSE_PROVIDER_DAILY | 900 | 30–100000 attempts |

Set identical settings on API and all worker/scheduler processes. The default memory mode preserves existing deployment and test configurations. PostgreSQL mode is required for a deployment-wide budget. Check account limits and lower the application limits if needed. No new credentials are required.

## Local migration

Stop API and worker. From backend with your virtualenv active, run `python -m app.migrate_provider_cache`; enter the existing local `airsense_user` database password. The command only connects to localhost and expects `airsense_db`; it does not touch Neon. If the account cannot create tables, run `app/sql/003_provider_cache.sql` as the local database owner and grant `SELECT, INSERT, UPDATE` on `provider_cache` and `SELECT, UPDATE` on `provider_budget` to `airsense_user`. Re-running the migration preserves existing cache/budget rows. Do not drop or reset the budget in production.

Run all unit tests with `AIRSENSE_PROVIDER_CACHE=memory` and `AIRSENSE_PUBLIC_ACCESS=off`, then enable `AIRSENSE_PROVIDER_CACHE=postgres` and `AIRSENSE_PUBLIC_ACCESS=on` for the actual API. The worker needs `AIRSENSE_PROVIDER_CACHE=postgres` as well. The frontend build does not require any new packages. Run `python scripts/cache_smoke.py http://127.0.0.1:8000 --origin http://localhost:5173` from the root. First status may be `provider` or `fresh-cache`; second must be `fresh-cache`. Run `public_smoke.py` and confirm the forecast is fresh.

## Cloud rollout (after local and CI verification)

1. Back up the Neon schema/data as appropriate. As the database owner, execute the full `backend/app/sql/003_provider_cache.sql` in the Neon SQL editor on the correct `airsense_db` database. Do not run it as `airsense_runtime`. The migration grants only required permissions to the existing restricted role and removes public grants for the new tables.
2. Set `AIRSENSE_PROVIDER_CACHE=postgres` in the new cloud backend and scheduler environments; keep `AIRSENSE_PUBLIC_ACCESS=on` on the public backend. Match provider quota settings on all instances. Keep existing TLS, scheduler tokens and operator security unchanged.
3. Verify the restricted Neon runtime role using the existing `app.verify_runtime_role` command with `AIRSENSE_PROVIDER_CACHE=postgres` set. This adds the two cache tables to the expected exact privilege checks.
4. Deploy the rebuilt image, verify readiness and run public/cache smoke tests using the HTTPS URL. Check forecast generation on all six cities. Do not run offline bulk historical ingestion using the production API key without separate quota planning.
5. Rollback: stop/restart components with `AIRSENSE_PROVIDER_CACHE=memory` if necessary (loses cross-process budget protection; use only temporarily). A code rollback can leave the new tables in place. No migration drops or modifies forecast, observation or auth tables.

## Validation scope

New mocked tests cover hits, TTL, concurrency, stale behavior, cooldown, retries, daily and rolling quota, storage failure, invalid responses and cache bounds. The cloud-release workflow now creates an isolated `airsense_cache_test` database and exercises persistence, shared quota atomicity, and shared cooldown. No production or Neon DB is touched by CI. Actual cloud traffic, frontend build and live provider behavior still require verification in your repository. No benchmark on real users has been performed.
