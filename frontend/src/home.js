// Small pure helpers for the "your air" screen.

const rad = Math.PI / 180;
export function km(a, b) {
  const h = 0.5 - Math.cos((b.lat - a.lat) * rad) / 2 + (Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * (1 - Math.cos((b.lon - a.lon) * rad))) / 2;
  return 12742 * Math.asin(Math.sqrt(h));
}

export const MAX_STATION_KM = 50;

export function nearestStation(stations, here) {
  // Estimates are not stations, and a station far away says little about here.
  const usable = (stations || []).filter((s) => s.aqi != null && s.lat != null && s.source !== "modelled");
  if (!here || !usable.length) return null;
  const nearest = usable.map((s) => ({ ...s, distance: km(here, s) })).sort((a, b) => a.distance - b.distance)[0];
  return nearest && nearest.distance <= MAX_STATION_KM ? nearest : null;
}

/** Change against the stored reading closest to 24 hours ago (within 2 hours). */
export function sinceYesterday(series, aqi, now = Date.now()) {
  const target = now - 24 * 3600e3;
  let best = null;
  for (const p of series || []) {
    const gap = Math.abs(new Date(p.t).getTime() - target);
    if (gap <= 2 * 3600e3 && (!best || gap < best.gap)) best = { gap, aqi: p.aqi };
  }
  return best && aqi != null ? aqi - best.aqi : null;
}

export const nextHours = (series, now = Date.now(), n = 24) =>
  (series || []).filter((p) => p.aqi != null && new Date(p.t).getTime() > now).slice(0, n);
