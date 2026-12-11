# V2.11.4 — Atlas interaction and accessibility refinement

Apply to V2.11.3 plus the Studio dependency fix and V2.11.2 visual QA package. This overlay preserves the VANH-inspired layout, existing provider APIs and deployment configuration. It adds no production dependencies.

Changes:
- Invalidate delayed GPS callbacks when a newer location selection, coordinate edit, search or calculation occurs, and on unmount. The browser's GPS request itself cannot be cancelled.
- Editing a search aborts its pending fetch and clears old results and errors.
- Arrow keys move chronologically between forecast buttons; Home/End select the first/last horizon. Tab and click still work. Selected values are announced via a status region. No provider requests result from forecast navigation.
- Label map region and returned numeric markers; expose watchlist column/row semantics, focus visibility and forced-colors support. Avoid animated map panning when reduced motion is requested.
- Extend synthetic Playwright checks for stale GPS callbacks, obsolete search results and forecast keyboard navigation.

Windows CMD, from frontend:
```
node --test tests/uiPreferences.test.js tests/geoIntelligence.test.js tests/studioDesign.test.js tests/atlasDesign.test.js
npm run build
npm audit --audit-level=high
```
Expected: 57 utility tests pass. From project root with the Vite frontend running and the existing UI QA virtual environment activated:
```
python scripts\ui_visual_check.py --base http://127.0.0.1:5173 --output artifacts/ui-qa/atlas-interaction
```
Inspect report.json and screenshots. This harness mocks APIs and blocks external map tiles; verify real map operation separately. It does not prove WCAG conformance or live cloud health. Do not deploy until build, browser verification and both CI workflows pass. No SQL or AppSail environment changes needed.

Validation in authoring environment: 57 Node utility tests; JSX transpile syntax and CSS parse; Python compilation; harness unit tests. Full Vite build and actual application browser scenarios require the user's checkout. Existing npm lockfile and Motion installation are intentionally not changed.
