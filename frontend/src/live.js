// Pure helpers that compare the current readings with the stored hourly ones (/api/replay).
const HOUR = 3600e3;
const hourKey = (ms) => new Date(Math.floor(ms / HOUR) * HOUR).toISOString().slice(0, 13);

/** The stored readings from `hours` before `now` (one hour of slack), or null. */
export function frameAt(frames, hours, now) {
  for (const back of [hours, hours + 1]) {
    const key = hourKey(now - back * HOUR);
    const hit = frames.find((f) => f.t.startsWith(key));
    if (hit) return hit.aqi;
  }
  return null;
}

/** Cities whose AQI moved most over `hours`. Modelled estimates are left out. */
export function movers(cities, frames, hours, now, count = 5) {
  const then = frameAt(frames, hours, now);
  if (!then) return null;
  const moved = cities
    .filter((c) => c.source !== "modelled" && c.aqi != null && then[c.id] != null)
    .map((c) => ({ city: c, delta: c.aqi - then[c.id] }))
    .filter((m) => m.delta !== 0);
  return {
    up: moved.filter((m) => m.delta > 0).sort((a, b) => b.delta - a.delta).slice(0, count),
    down: moved.filter((m) => m.delta < 0).sort((a, b) => a.delta - b.delta).slice(0, count),
  };
}

/** Stored values for one city, oldest first, ending with the current reading. */
export function trail(frames, city, now) {
  const current = hourKey(now);
  const past = frames.filter((f) => !f.t.startsWith(current) && f.aqi[city.id] != null).map((f) => f.aqi[city.id]);
  return city.aqi == null ? past : [...past, city.aqi];
}

/** How many cities show a different AQI than before. */
export function changedCount(before, cities) {
  return cities.filter((c) => before.has(c.id) && before.get(c.id) !== c.aqi).length;
}
