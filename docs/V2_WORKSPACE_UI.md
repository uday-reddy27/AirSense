# AirSense V2.3 — responsive public workspace

## Scope
Applies over the V2.2 provider cache package. No backend, SQL migration, model, API contract, dependency manifest or lockfile changes. The existing operator authentication mode remains available; public mode still requires no visitor login. The desktop sidebar remains visible above 900px; on smaller screens the header opens a normal-flow navigation disclosure. Escape closes it and navigation focuses the destination heading.

## Setup (Windows Command Prompt)
From repository root on `airsense-v2`, verify a clean tree and extract this archive over the project root. Run `node --test frontend/tests/uiPreferences.test.js`. From `frontend`, run `npm ci`, `npm run build`, and `npm run dev`. Restart the backend and worker using the same V2.2 environment, database, credentials and quotas if they are not running. Do not disable server security. No extra npm package, payment account, or migration is required. Run `python scripts\cache_smoke.py http://127.0.0.1:8000 --origin http://localhost:5173` and `python scripts\public_smoke.py http://127.0.0.1:8000 --origin http://localhost:5173` from the repo root while the application is running.

## Browser acceptance checks
Use a private browser window, then check all eight workspace pages at desktop (1440px), tablet (768px), phone (390px) and narrow phone (320px) widths. Check for document-level horizontal overflow; data tables may intentionally scroll within their own containers. Check browser console for errors. Test:

- Public mode opens without password input or sign-out. In a separate operator-mode test, authentication still works and private operations remain protected.
- Theme control supports light, dark, and system. Switch themes, reload, and change OS/browser preferred color scheme in system mode. Check chart ticks, tooltips, gauges, form fields, map popup text, analytics, and monitoring panels. Verify print preview in both themes.
- Mobile menu opens and closes with a click and Escape, hidden menu links are not keyboard focus targets, Tab and skip link reach the workspace, and page navigation focuses the heading. Desktop navigation remains visible.
- City chips select the same trained city as manual search. Reload remembers one of the six supported cities; free-text locations are not saved by this preference feature. Search outside the trained cities still shows supported live observations but not an advanced forecast. Refresh reloads the displayed selection rather than unsent text.
- Throttle the network in browser dev tools to inspect loading skeletons. Navigate away during overview fetch; returning should work. Duplicate clicks while loading must not submit duplicate browser requests. Abort on navigation stops client updates, not necessarily server-side work.
- Provider, cached, stale, and simulated statuses retain original observation timestamp and separate AQI scales. The stale warning remains visible. Check 24-hour forecast, manual prediction, history, maps, monitoring, analytics and CSV export. Missing forecasts remain visibly unavailable; no fabricated data.
- Expand the forecast chart's data table, confirm values match saved forecast target times, and verify it is keyboard scrollable. Use reduced-motion mode to confirm spinner/skeleton animation stops.

## Storage and performance decisions
Only theme and allowlisted last selected city are persisted in localStorage, not credentials, predictions or arbitrary search text. Defaults to OS theme and Hyderabad when storage is unavailable. Existing chart colors retain their semantic roles, and map tiles are not filtered in dark mode. No automatic polling, prefetch or additional provider calls are introduced. PWA/service worker installation and offline data caching are deferred; offline environmental readings must not be presented as current observations.

## Validation scope
11 dependency-free Node tests exercise preference storage, theme resolution, city normalization and cache status labels. JSX syntax and CSS/YAML parsing were checked. Full Vite build and browser acceptance checks require the existing project lockfile and installed dependencies; the supplied source archive did not contain them. CI now runs the Node tests before its existing Docker build. This is not a browser-tested release or a measured accessibility/performance certification.
