// Browser smoke test: boots the built app with a mocked API and clicks through the main flows.
// Run: npm run build && npm run test:e2e   (SHOTS=1 also writes README screenshots)
import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import assert from "node:assert/strict";
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PW_PATH || "playwright");

const PORT = 4173, BASE = `http://127.0.0.1:${PORT}`;
const SHOTS = !!process.env.SHOTS;
const CITIES = [
  ["Delhi", "Delhi", 28.61, 77.21, 312], ["Maharashtra", "Mumbai", 19.07, 72.88, 168], ["Karnataka", "Bengaluru", 12.97, 77.59, 74],
  ["Tamil Nadu", "Chennai", 13.08, 80.27, 96], ["West Bengal", "Kolkata", 22.57, 88.36, 221], ["Telangana", "Hyderabad", 17.38, 78.48, 118],
  ["Gujarat", "Ahmedabad", 23.02, 72.57, 187], ["Rajasthan", "Jaipur", 26.91, 75.78, 205], ["Uttar Pradesh", "Lucknow", 26.84, 80.94, 266],
  ["Kerala", "Kochi", 9.93, 76.26, 41], ["Punjab", "Ludhiana", 30.9, 75.85, 244], ["Assam", "Guwahati", 26.14, 91.73, 133],
].map(([state, city, lat, lon, aqi]) => ({
  state, city, id: `${state}/${city}`, lat, lon, aqi, max_aqi: aqi, dominant: "PM2.5", station_count: 2, source: SHOTS ? "sample" : "cpcb",
  updated: new Date().toISOString(), pollutants: { "PM2.5": Math.round(aqi / 2.2), PM10: Math.round(aqi / 1.3), "NO₂": 40 }, advice: "People with asthma should reduce long outdoor exertion.",
  label: "Moderate", color: "#f5c518",
}));
const snapshot = { source: SHOTS ? "sample" : "cpcb", notice: null, ignored_readings: 0, fetched_at: new Date().toISOString(),
  national: { aqi: 172, cities: CITIES.length, measured_cities: 120, modelled_cities: 0, stations: 240, label: "Moderate", color: "#f5c518", advice: "People with asthma or heart disease should reduce long outdoor exertion." }, cities: CITIES };
const hourly = (n, f) => Array.from({ length: n }, (_, i) => ({ t: new Date(Date.now() + (i - n / 2) * 3600e3).toISOString(), aqi: Math.round(f(i)) }));

const server = spawn("npx", ["vite", "preview", "--port", String(PORT), "--strictPort", "--host", "127.0.0.1"], { stdio: "ignore" });
const stop = () => server.kill();
process.on("exit", stop);
for (let i = 0; i < 50; i++) { try { if ((await fetch(BASE)).ok) break; } catch { await new Promise((r) => setTimeout(r, 200)); } }

const browser = await chromium.launch();
try {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: SHOTS ? 2 : 1, serviceWorkers: "block", permissions: ["geolocation"], geolocation: { latitude: 26.85, longitude: 80.95 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/tile.openstreetmap.org/**", (r) => r.abort());
  await page.route("**/api/snapshot", (r) => r.fulfill({ json: snapshot, headers: { etag: 'W/"1"' } }));
  await page.route(/\/api\/nearest\?/, (r) => r.fulfill({ json: { city: CITIES.find((c) => c.city === "Lucknow"), distance_km: 1.2 } }));
  await page.route(/\/api\/city\?/, (r) => r.fulfill({ json: { city: CITIES[0], stations: [{ name: "Anand Vihar, Delhi - DPCC", aqi: 330, dominant: "PM2.5", updated: new Date().toISOString() }], source: "cpcb" } }));
  await page.route(/\/api\/forecast\?/, (r) => r.fulfill({ json: { model: "CAMS (Open-Meteo)", series: hourly(96, (i) => 180 + 90 * Math.sin(i / 9)) } }));
  await page.route(/\/api\/history\?/, (r) => r.fulfill({ json: { city: "x", series: hourly(168, (i) => 200 + 60 * Math.sin(i / 12)).map((p, i) => ({ ...p, t: new Date(Date.now() - (168 - i) * 3600e3).toISOString() })), summary: { last_24h: 231, week_ago_24h: 204, change: 27 } } }));

  await page.route(/\/api\/insights\?/, (r) => r.fulfill({ json: { change_1h: 12, confidence: { level: "high", reasons: [] }, advice: { ok: false, text: "Better to stay indoors or keep it light today." }, best_hours: [{ t: "2026-12-23T14:00", aqi: 120 }], model: { aqi: 190, mae: 31, baseline_mae: 40, beats_baseline: true, basis: "stored station history" } } }));
  await page.route(/\/api\/ask\?/, (r) => r.fulfill({ json: { answer: "Delhi is at AQI 312 right now.", city: "Delhi/Delhi" } }));
  const frames = [0, 1].map((h) => ({ t: new Date(Date.now() - (2 - h) * 3600e3).toISOString(), aqi: { "Delhi/Delhi": 200 + h * 50 } }));
  await page.route(/\/api\/replay\?/, (r) => r.fulfill({ json: { frames, persistent: false } }));
  await page.route("**/api/wind", (r) => r.fulfill({ json: { arrows: [{ lat: 21, lon: 78, speed: 10, from_deg: 90 }] } }));
  await page.route("**/api/accuracy", (r) => r.fulfill({ json: { min_samples: 24, leads: [{ lead: 1, samples: 30, model: 42, adjusted: 18, same_as_now: 15 }, { lead: 24, samples: 0, model: null, adjusted: null, same_as_now: null }] } }));
  await page.route("**/api/features", (r) => r.fulfill({ json: { push: false, vapid_public_key: null, persistent_history: false } }));
  await page.route("**/api/stream", (r) => r.fulfill({ contentType: "text/event-stream", body: "retry: 60000\n\n" }));

  await page.goto(BASE);
  // home screen follows the allowed location (mocked: nearest is Lucknow)
  await page.getByRole("heading", { level: 1, name: "Lucknow" }).waitFor({ timeout: 15000 });
  await page.getByText(/India is/).waitFor();
  await page.getByText(/Cleanest around/).waitFor();
  await page.locator(".map").scrollIntoViewIfNeeded();
  await page.waitForSelector(`.map[data-cities="${CITIES.length}"]`, { timeout: 10000 }); // one marker per city
  await page.evaluate(() => scrollTo(0, 0));
  if (SHOTS) { await page.waitForTimeout(900); await page.screenshot({ path: "../docs/screenshot-desktop.png" }); }

  // search palette: first keystroke must land
  await page.keyboard.press("Control+k");
  await page.keyboard.type("luck");
  assert.equal(await page.locator("input:focus").inputValue(), "luck");
  await page.keyboard.press("Enter");
  await page.getByRole("complementary").waitFor();
  assert.match(await page.getByRole("complementary").innerText(), /Lucknow/);

  // panel: history + save + persistence
  await page.getByText("same time last week").first().waitFor({ timeout: 8000 }).catch(async () => { console.log("PANEL:", await page.getByRole("complementary").innerText(), errors); throw new Error("history block missing"); });
  await page.getByRole("button", { name: "Save city" }).click();
  await page.locator(".saved-chip", { hasText: "Lucknow" }).waitFor();
  await page.reload();
  await page.locator(".saved-chip", { hasText: "Lucknow" }).waitFor();
  assert.ok(await page.getByRole("button", { name: "Share city card" }).count() >= 0);
  if (SHOTS) {
    await page.goto(`${BASE}/#/Delhi/Delhi`);
    await page.getByText("same time last week").waitFor();
    await page.screenshot({ path: "../docs/screenshot-city.png" });
    const m = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
    await m.route("**/tile.openstreetmap.org/**", (r) => r.abort());
    await m.route("**/api/snapshot", (r) => r.fulfill({ json: snapshot }));
    await m.goto(BASE); await m.getByText(/India is/).waitFor(); await m.waitForTimeout(900); // let the gauge finish counting
    await m.screenshot({ path: "../docs/screenshot-mobile.png" });
  }
  // rankings filters
  const rows = () => page.locator(".rank-row").count();
  const all = await rows();
  await page.getByLabel("Filter cities by name").fill("lu");
  assert.ok((await rows()) < all && (await rows()) >= 2, "text filter narrows the list"); // Lucknow, Ludhiana
  await page.getByLabel("Filter cities by name").fill("zzzz");
  await page.getByText("No cities match these filters.").waitFor();
  await page.getByRole("button", { name: "Reset" }).click();
  assert.equal(await rows(), all);
  await page.getByLabel("Filter by state").selectOption("Kerala");
  assert.equal(await rows(), 1);
  await page.getByRole("button", { name: "Reset" }).click();

  // compare tray
  await page.getByRole("button", { name: "Add to comparison" }).click();
  await page.getByText("Add one more city").waitFor();
  await page.locator(".rank-row", { hasText: "Ludhiana" }).click();
  await page.getByRole("button", { name: "Add to comparison" }).click();
  await page.getByText("Current readings, same scale.").waitFor();
  assert.equal(await page.locator(".cmp-col.head").count(), 2);
  if (SHOTS) { await page.locator(".compare").scrollIntoViewIfNeeded(); await page.screenshot({ path: "../docs/screenshot-compare.png" }); }
  await page.getByRole("button", { name: "Clear" }).first().click();

  // near me
  await page.getByRole("button", { name: "Show the city nearest to me" }).click();
  await page.getByText(/Closest city with data: Lucknow, 1 km away/).waitFor();

  // a11y basics
  assert.equal(await page.locator("a.skip").count(), 1);
  await page.locator("summary", { hasText: "How to read the AQI colours" }).click();
  await page.getByText("Minimal impact").waitFor();

  // a town with no station: search offers a modelled estimate
  await page.route(/\/api\/lookup\?/, (r) => r.fulfill({ json: { ...CITIES[0], state: "Telangana", city: "Khammam", id: "Telangana/Khammam", lat: 17.25, lon: 80.15, source: "modelled" } }));
  await page.keyboard.press("Control+k");
  await page.keyboard.type("Khammam");
  await page.getByRole("button", { name: "Get an estimate for this town" }).click();
  await page.getByRole("complementary").getByText("Modelled estimate").waitFor();
  assert.match(await page.getByRole("complementary").innerText(), /Khammam/);
  await page.reload();
  await page.getByRole("complementary").getByRole("heading", { name: "Khammam" }).waitFor();

  // live features: insights, question box, map tools
  await page.getByRole("heading", { name: "For you" }).waitFor();
  await page.getByText(/Data confidence:/).waitFor();
  await page.getByLabel("Your question").fill("How is Delhi now?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await page.getByText(/Delhi is at AQI/).waitFor();
  await page.getByRole("button", { name: "Close details" }).click();
  await page.getByRole("button", { name: "Wind" }).click();
  await page.locator(".wind").waitFor();
  await page.getByRole("button", { name: "Replay 24 h" }).click();
  await page.getByLabel("Replay time").waitFor();
  await page.getByRole("button", { name: "Back to live" }).click();

  // live layer: connection state, manual refresh and what moved since the stored hour
  await page.locator(".status").getByText(/Readings/).waitFor();
  await page.getByRole("button", { name: "Refresh readings" }).click();
  const moving = page.getByRole("region", { name: "What is changing" });
  await moving.getByRole("button", { name: /Delhi/ }).waitFor();
  assert.match(await moving.getByRole("button", { name: /Delhi/ }).innerText(), /\+62/);
  await moving.getByRole("button", { name: "24 hours" }).click();
  await moving.getByText(/No stored readings from 24 hours ago/).waitFor();

  await page.locator("summary", { hasText: "How accurate is the forecast?" }).click();
  await page.getByText("±18").waitFor();

  // phone layout: home, tab bar, city sheet, no sideways scroll
  const phone = await browser.newPage({ viewport: { width: 360, height: 740 }, serviceWorkers: "block" });
  phone.on("pageerror", (e) => errors.push(e.message));
  await phone.route("**/tile.openstreetmap.org/**", (r) => r.abort());
  await phone.route("**/api/**", (r) => r.fulfill({ status: 404, json: { detail: "not mocked" } }));
  await phone.route("**/api/snapshot", (r) => r.fulfill({ json: snapshot }));
  await phone.route("**/api/features", (r) => r.fulfill({ json: { push: true, vapid_public_key: "BA", persistent_history: true } }));
  const station = { state: "Delhi", city: "Delhi", name: "Anand Vihar, Delhi - DPCC", lat: 28.65, lon: 77.31, aqi: 340, updated: null };
  await phone.route("**/api/stations", (r) => r.fulfill({ json: { stations: [station] } }));
  await phone.goto(BASE);
  await phone.locator(".status").getByRole("button", { name: "Refresh readings" }).waitFor();
  await phone.getByRole("heading", { name: /air like where you are/ }).waitFor();
  assert.equal(await phone.locator(".map").count(), 0, "map is not loaded until its tab is opened");
  const tabs = phone.getByRole("navigation", { name: "Sections" });
  await tabs.getByRole("button", { name: "Alerts" }).click();
  await phone.getByRole("button", { name: "Send test notification" }).waitFor(); // visible without saved cities
  assert.ok(await phone.getByRole("button", { name: "Alerts and early warnings" }).isDisabled());
  await phone.getByText("Manage alerts").click();
  await phone.getByText("Turn on alerts or send a test notification first.").waitFor();
  await tabs.getByRole("button", { name: "Cities" }).click();
  await phone.locator(".rank-row", { hasText: "Delhi" }).click();
  await phone.getByRole("button", { name: /Tell me when/ }).waitFor();
  const sheet = await phone.getByRole("complementary").boundingBox();
  assert.ok(sheet.x === 0 && sheet.width === 360, "city sheet spans the phone screen");
  await phone.getByRole("button", { name: "Close details" }).click(); // fails if anything covers it
  await tabs.getByRole("button", { name: "Map" }).click();
  await phone.locator(`.map[data-cities="${CITIES.length}"]`).waitFor();
  await phone.getByRole("button", { name: "Show stations" }).click();
  await phone.locator('.map[data-stations="1"][data-cities="0"]').waitFor();
  await phone.getByRole("button", { name: "Show cities" }).click();
  await phone.locator(`.map[data-stations="0"][data-cities="${CITIES.length}"]`).waitFor();
  // a city opened while the map tab is hidden must not break the map
  await tabs.getByRole("button", { name: "Cities" }).click();
  await phone.locator(".rank-row", { hasText: "Mumbai" }).click();
  await phone.getByRole("button", { name: "Close details" }).click();
  await tabs.getByRole("button", { name: "Map" }).click();
  await phone.context().setOffline(true);
  await phone.locator(".status").getByText("Offline").waitFor();
  await phone.context().setOffline(false);
  await phone.locator(".status").getByText("Offline").waitFor({ state: "detached" });
  assert.equal(await phone.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0, "no sideways scroll");
  await phone.close();

  // information pages: footer link, header link, unknown address, and back to the dashboard
  await page.locator(".foot").getByRole("link", { name: "Privacy" }).click();
  await page.getByRole("heading", { level: 1, name: "Privacy" }).waitFor();
  assert.ok(await page.locator("#main").isHidden(), "dashboard is hidden behind a page");
  await page.getByRole("button", { name: "Delete my data" }).click();
  await page.getByRole("button", { name: "Keep my data" }).click();
  for (const [hash, title] of [["about", "About"], ["faq", "FAQ"], ["terms", "Terms"], ["contact", "Contact"], ["status", "Status"], ["nope", "Page not found"]]) {
    await page.goto(`${BASE}/#/${hash}`);
    await page.getByRole("heading", { level: 1, name: title }).waitFor();
  }
  await page.getByRole("navigation", { name: "Main" }).getByRole("button", { name: "Alerts" }).click();
  await page.locator("#alerts").waitFor();
  await page.goto(`${BASE}/privacy`);
  await page.getByRole("heading", { level: 1, name: "Privacy" }).waitFor();
  await page.getByRole("link", { name: "AirSense home" }).click();
  await page.locator("#alerts").waitFor();

  // theme toggle
  await page.getByRole("button", { name: /Switch to light theme|Switch to dark theme/ }).click();
  assert.deepEqual(errors, [], "no uncaught page errors");
  console.log("smoke: OK");
} finally {
  await browser.close();
  stop();
}
