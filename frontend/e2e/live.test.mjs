import assert from "node:assert/strict";
import { changedCount, frameAt, movers, trail } from "../src/live.js";

const now = Date.parse("2026-12-24T12:30:00Z");
const frames = [
  { t: "2026-12-23T12:00:00Z", aqi: { a: 100, b: 200, m: 10 } },
  { t: "2026-12-24T11:00:00Z", aqi: { a: 150, b: 180, m: 10 } },
  { t: "2026-12-24T12:00:00Z", aqi: { a: 160, b: 170 } },
];
const cities = [{ id: "a", aqi: 160 }, { id: "b", aqi: 170 }, { id: "m", aqi: 90, source: "modelled" }, { id: "new", aqi: 50 }];

assert.equal(frameAt(frames, 1, now).a, 150);
assert.equal(frameAt(frames, 24, now).a, 100);
assert.equal(frameAt(frames, 6, now), null, "no guess when that hour was not stored");
const hour = movers(cities, frames, 1, now);
assert.deepEqual(hour.up.map((m) => [m.city.id, m.delta]), [["a", 10]]);
assert.deepEqual(hour.down.map((m) => [m.city.id, m.delta]), [["b", -10]]);
assert.equal(movers(cities, [], 1, now), null);
assert.deepEqual(trail(frames, cities[0], now), [100, 150, 160]);
assert.equal(changedCount(new Map([["a", 150], ["b", 170]]), cities), 1);
console.log("live: OK");
