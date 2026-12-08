import test from "node:test";
import assert from "node:assert/strict";
import { THEMES, TRAINED_CITIES, THEME_KEY, CITY_KEY, readPreference, writePreference, resolveTheme, canonicalCity, cacheLabel } from "../src/uiPreferences.js";

function storage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return { getItem: key => map.get(key) ?? null, setItem: (key, value) => map.set(key, value) };
}
test("first visit defaults to system theme", () => assert.equal(readPreference(storage(), THEME_KEY, THEMES, "system"), "system"));
test("explicit theme persists across reads", () => {
  const s = storage();
  assert.equal(writePreference(s, THEME_KEY, "dark", THEMES), true);
  assert.equal(readPreference(s, THEME_KEY, THEMES, "system"), "dark");
});
test("unknown preferences fall back and cannot be written", () => {
  const s = storage({ [THEME_KEY]: "unknown" });
  assert.equal(readPreference(s, THEME_KEY, THEMES, "system"), "system");
  assert.equal(writePreference(s, THEME_KEY, "invalid", THEMES), false);
  assert.equal(s.getItem(THEME_KEY), "unknown");
});
test("blocked browser storage does not break the dashboard", () => {
  const s = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } };
  assert.equal(readPreference(s, THEME_KEY, THEMES, "system"), "system");
  assert.equal(writePreference(s, THEME_KEY, "light", THEMES), false);
  assert.equal(writePreference(null, THEME_KEY, "light", THEMES), false);
});
test("system mode follows OS light/dark setting", () => {
  assert.equal(resolveTheme("system", true), "dark");
  assert.equal(resolveTheme("system", false), "light");
});
test("explicit light/dark overrides the operating system", () => {
  assert.equal(resolveTheme("light", true), "light");
  assert.equal(resolveTheme("dark", false), "dark");
});
test("all six supported city names normalize", () => {
  for (const city of TRAINED_CITIES) assert.equal(canonicalCity(` ${city.toUpperCase()}, India `), city);
});
test("city matching never assigns foreign or unsupported cities to the model", () => {
  for (const city of ["Hyderabad,PK", "London,GB", "Pune", "Delhi,IN,extra", ""]) assert.equal(canonicalCity(city), null);
});
test("only known city preferences are persisted", () => {
  const s = storage();
  assert.equal(writePreference(s, CITY_KEY, "Delhi", TRAINED_CITIES), true);
  assert.equal(writePreference(s, CITY_KEY, "private address", TRAINED_CITIES), false);
  assert.equal(readPreference(s, CITY_KEY, TRAINED_CITIES, "Hyderabad"), "Delhi");
});
test("cache labels distinguish provider, fresh and stale responses", () => {
  assert.equal(cacheLabel("provider"), "Provider response");
  assert.equal(cacheLabel("fresh-cache"), "Cached response");
  assert.equal(cacheLabel("stale-cache"), "Stale cached response");
});
test("missing and unknown cache status never claim freshness", () => {
  for (const state of [undefined, null, "unknown", "constructor", "__proto__"]) assert.equal(cacheLabel(state), null);
});
