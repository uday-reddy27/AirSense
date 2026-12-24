// Phone performance with a realistic number of cities: `node e2e/perf.mjs` after `npm run build`.
import { chromium } from "playwright";
import { preview } from "vite";

const server = await preview({ preview: { port: 4188, strictPort: true }, logLevel: "error" });
const AQI = (i) => 30 + ((i * 37) % 400);
const cities = Array.from({ length: 300 }, (_, i) => ({
  state: `State ${i % 28}`, city: `City ${i}`, id: `State ${i % 28}/City ${i}`, lat: 9 + ((i * 7.3) % 23), lon: 70 + ((i * 11.1) % 24), aqi: AQI(i), dominant: "PM2.5",
  station_count: 2, source: "cpcb", updated: new Date().toISOString(), pollutants: {}, advice: "Advice.", label: "Moderate", color: "#f5c518",
}));
const snapshot = { source: "cpcb", notice: null, ignored_readings: 0, fetched_at: new Date().toISOString(),
  national: { aqi: 150, cities: 300, measured_cities: 300, modelled_cities: 0, stations: 570, label: "Moderate", color: "#f5c518", advice: "Advice." }, cities };

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const runs = [];
for (let n = 0; n < 3; n++) {
  const page = await browser.newPage({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true, serviceWorkers: "block" });
  await page.route("**/api/**", (r) => r.fulfill({ json: {} }));
  await page.route("**/api/snapshot", (r) => r.fulfill({ json: snapshot }));
  await page.route("**/api/features", (r) => r.fulfill({ json: { push: false } }));
  await page.route("**/tile.openstreetmap.org/**", (r) => r.abort());
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });
  await page.addInitScript(() => {
    window.__long = 0;
    new PerformanceObserver((l) => l.getEntries().forEach((e) => { window.__long += e.duration - 50; })).observe({ type: "longtask", buffered: true });
  });
  const t0 = Date.now();
  await page.goto("http://localhost:4188/");
  await page.getByText("India is").waitFor({ state: "attached" });
  const ready = Date.now() - t0;
  await page.waitForTimeout(3000);
  const load = await page.evaluate(() => window.__long);
  const tab = page.getByRole("navigation", { name: "Sections" }).getByRole("button", { name: "Map" });
  await tab.click();
  await page.locator(".leaflet-control-zoom-in").waitFor();
  await page.waitForTimeout(2500);
  await page.evaluate(() => { window.__long = 0; });
  const z0 = Date.now();
  for (const dir of ["in", "in", "out", "out"]) { await page.locator(`.leaflet-control-zoom-${dir}`).click(); await page.waitForTimeout(600); }
  const zoom = Math.round(await page.evaluate(() => window.__long));
  runs.push({ zoom, ready, blocked: Math.round(load), nodes: await page.evaluate(() => document.getElementsByTagName("*").length) });
  await page.close();
}
const median = (k) => runs.map((r) => r[k]).sort((a, b) => a - b)[1];
console.log(`content ready ${median("ready")} ms, main thread blocked ${median("blocked")} ms, ${median("nodes")} elements after map opens, zooming blocked ${median("zoom")} ms`);
await browser.close();
await server.close();
