# V2.11.3 — AirSense Atlas

Reference: VANH, [Air Quality Dashboard](https://dribbble.com/shots/23236742-Air-Quality-Dashboard). Original AirSense implementation inspired by the charcoal icon rail, map/AQI split, environmental row, forecast matrix and watchlist. No source artwork or sample readings are bundled.

## Prerequisites

Apply after V2.11.1 Studio and V2.11.2 Visual QA. Preserve your actual package.json and package-lock.json (including Motion installed during V2.11.1). This overlay adds no dependencies and does not modify the database, API, security gate, credentials, Dockerfile or deployment configuration. Existing theme preferences are retained; select Dark for the reference appearance. The public desktop shell uses an icon rail; operator controls retain the full sidebar. Other workspaces retain their functions and receive shared charcoal/light tokens, not bespoke structural rewrites.

## Behavior

- Search, optional GPS and coordinate forms remain explicit user actions. AQI requests retain 0.1-degree rounding. Search and map tiles use the existing providers.
- The numeric marker is at the returned model-grid coordinates, not a measurement station. Unqueried city markers are neutral. The map's dark tile filter is visual only; data marker colors are unaffected.
- The seven fixed city presets store at most one successful response per rounded preset cell in component memory, discarded on unmount. Selecting a preset does not fetch anything. Watchlist values are previous results for the same rounded request cell, not continuously updated city readings. Stale-cache status and model valid time remain visible.
- The forecast is a matrix of Now, +1, +3, +6, +12, +24, +48 and +72 hours. The outlook plot uses only returned values and bounds. Bounds are not prediction confidence intervals. No data is interpolated.
- Environmental values are CAMS surface concentrations in micrograms per cubic metre. Weather is not invented from CAMS pollutant data; separate existing weather workflows remain unchanged. The reference's health tips are replaced by source/context notes rather than personalized advice.
- Full concentration/sample and forecast evidence remains accessible in a disclosure. OpenAQ is unchanged.

## Windows CMD installation

From a clean `airsense-v2` branch, download the overlay into Downloads and extract its contents into C:\air-quality-system. Review `git diff --check` and `git status --short` before building.

```
cd /d C:\air-quality-system\frontend
npm ci
node --test tests/uiPreferences.test.js tests/geoIntelligence.test.js tests/studioDesign.test.js tests/atlasDesign.test.js
npm run build
npm audit --audit-level=high
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

In another CMD, use the V2.11.2 Playwright environment:

```
cd /d C:\air-quality-system
.venv-ui-qa\Scripts\activate
python scripts\ui_visual_check.py --base http://127.0.0.1:5173 --output artifacts/ui-qa/atlas
```

The local harness intercepts all API calls, blocks external tiles and checks all five responsive sizes. Review the screenshots manually. Also run the real backend locally to inspect actual map tiles, marker placement, live provider responses, real navigation and all legacy data-rich workspace states. Do not use fixture results as proof of live data or security.

## Evidence collected when preparing the overlay

- 50/50 Node utility tests (12 new Atlas tests, 38 existing).
- 5/5 visual harness unit/helper checks.
- JSX/JS syntax via TypeScript parser, CSS via PostCSS, CI YAML via PyYAML.
- Isolated Chromium tests at 1440, 1280, 768, 390 and 320 CSS-pixel viewport widths: actual NationwideWorkspace and AtlasUI components transpiled and run with a locally available React 18.2 runtime, mocked API data and stand-ins for Leaflet, Lucide and OpenAQ. Checked no horizontal overflow in both themes, AQI result, forecast range/missing selection, watchlist snapshot retention and no request on selection. This is NOT a full Vite build or real Leaflet/browser integration test.
- Full npm installation/build and actual app verification were unavailable in the preparation environment (npm DNS failure, archived checkout missing lockfile and Vite build inputs). Run those checks in your real repository. The overlay assumes your previously installed Motion dependency and lockfile.

## Deployment

Commit the nine overlay files after tests pass. Wait for both existing GitHub Actions workflows to pass. Build the existing unified linux/amd64 image using the unchanged Dockerfile; update only the source of the existing `airsense-probe` entry in C:\AirSense-Catalyst\catalyst.json, then run `catalyst deploy --only appsail:airsense-probe`. Keep service ID 63097000000045002 and https://airsense.development.catalystappsail.in. Verify readiness, public smoke, environment and FIRMS tests independently. No new service or migration is needed.
