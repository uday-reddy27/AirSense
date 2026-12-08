# AirSense V2.4 — Geospatial intelligence

## Scope and compatibility

This package overlays V2.3 (including V2.1, V2.1.1 and V2.2). It changes the frontend map and adds pure JavaScript tests. The monitoring and alerts workspace remains in `GeoWorkspace.jsx`; its 60-second refresh is retained. No backend, model, security, schema, provider-budget or npm dependency changes are required. No visitor login is added.

## Features and data semantics

- Eight map layers: saved 24-hour predicted AQI proxy, AQI proxy at input time, PM2.5, PM10, NO2, SO2, CO and O3. Pollutants are stored model inputs (µg/m³), not live station observations or pollutant forecasts.
- Selectable proportional-area or uniform city markers, approximate city centers, AQI proxy category colors, neutral pollutant markers and explicit missing/stale status. This is not an interpolated heatmap, official CPCB data or a measured geographic footprint. The minimum radius is 9 px, maximum 30 px. AQI reference maximum is 500; pollutant reference maximum is the largest usable value among the six cities. Switching pollutant layers changes units and relative scale.
- City comparisons with six selectable cities, chart, and keyboard-accessible table. In the predicted AQI layer, input AQI and predicted AQI are shown together. Different input timestamps may make comparisons non-simultaneous.
- A recent record must have a valid AQI proxy, matching city, explicit time zone, input no more than six hours old and a future target. Invalid, stale and missing layer values are not ranked. The map displays stored records; it does not validate them against the currently loaded model version. That check remains part of the public forecast endpoint.
- The timeline requests at most 48 returned records for the selected city and retains up to 24 distinct input timestamps, using the highest ID for duplicate input times. It is a historical record explorer, not a future hourly series. Gaps are not interpolated. Historical records can be expired or from older model versions. The map always shows the latest records, not the timeline selection.
- Geolocation is explicit opt-in and uses browser geolocation with a ten-second timeout, low-accuracy request and no persistence. Matching is local using great-circle distance. Coordinates are not sent to AirSense or written to storage. The browser/OS may use its own location service; third-party map tiles are still loaded around the selected city, not the user's coordinates. HTTPS or localhost is required. Permission denial, timeout, cancellation and unsupported contexts have manual alternatives. The nearest supported city can be far away, so it is not a local AQI reading.
- Map refresh is every five minutes rather than one minute; automatic map refresh is skipped while the document is hidden. Layer, size and comparison toggles reuse in-memory data. Changing city fetches only its history. Requests abort when the workspace unmounts; changing timeline city or reloading aborts the prior history request. No new OpenWeather calls or on-demand forecast generation are introduced. Shared public limits continue to apply. The map makes six history requests per refresh plus one initial or selected-city history request; manual refreshes are additional. Third-party basemap tile requests are separate.
- Existing Leaflet tile URL and attribution settings are preserved. Verify provider terms and tile capacity before a large public release; tile delivery is not guaranteed. If tile requests fail, numeric records remain accessible.

## Apply (Windows CMD)

From the repository root on `airsense-v2`, confirm a clean tree and fast-forward from origin. Stop Vite, extract the ZIP directly into `C:\air-quality-system`, and run `git diff --check`. Keep the backend and forecasting worker running with their V2.2 configuration. If either is stopped, restart it using the existing local environment settings and `python -m app.run_secure` / `python -m app.worker_runtime` from backend. Do not turn security off.

```
node --test frontend/tests/uiPreferences.test.js frontend/tests/geoIntelligence.test.js
cd frontend
npm ci
npm run build
npm audit --audit-level=high
npm run dev
```

Open http://localhost:5173, use an incognito window, navigate to Pollution Map, and confirm the six supported cities load. If the map is grey, inspect the stored forecast history and worker logs; do not generate forecasts via a public visitor request. The public history endpoint should return items without authentication.

## Local acceptance

1. Check all eight layers; units and legend must change correctly. A real zero must remain zero; unavailable values must show a dash. Compare input/predicted AQI in the default layer.
2. Check proportional and uniform marker size, marker popups, city selector, map reset and the table when tile loading fails.
3. Filter comparison cities; the chart and table must agree. Stale/invalid values must never be ranked. Check keyboard and narrow mobile layouts, both themes.
4. Select different cities quickly; the timeline must not display a previous city's data. Use the slider, previous/next and table selection. Reload history; check timestamps and model versions. The map must continue showing latest data, not selected historical records.
5. Allow location and verify the nearest city and approximate distance. Deny permission and verify manual selection remains available. Cancel or navigate away during a request. Verify browser Network requests do not contain user coordinates.
6. In Network tools, filter `/api/temporal/history`. Layer toggles should not trigger history requests. The map should make six latest-record requests on initial load and five-minute refresh (while visible); timeline loads one request on selection/reload. No map requests to `/api/observations` or `/api/temporal/run` are needed. Existing V2.2 cache and public smoke tests still pass.
7. Verify monitoring, overview, analytics, CSV export, manual prediction and fresh forecast remain functional; check GitHub Actions. Public access remains anonymous.

## Tests and release

28 pure frontend tests passed in the preparation environment (17 new + 11 existing). JSX and CSS parse checks and workflow YAML parsing passed. Actual Vite build, Leaflet rendering, browser permission flows, live API calls and CI were not executable from the supplied archive (no lockfile or installed application npm dependencies). Run the above checks locally before pushing. CI now invokes both test files inside its existing Node container.

Stage `frontend/src/GeoWorkspace.jsx`, `frontend/src/geoIntelligence.js`, `frontend/src/geo.css`, `frontend/tests/geoIntelligence.test.js`, `.github/workflows/ci.yml`, and `docs/V2_GEOSPATIAL_INTELLIGENCE.md`. Commit and push to `airsense-v2` after verification. Rollback by reverting the V2.4 commit; no migration reversal is needed.
