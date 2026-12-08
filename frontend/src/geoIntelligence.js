// Pure, testable helpers for saved city forecasts. No network or storage.
export const CITIES = [
  { name: "Hyderabad", position: [17.3850, 78.4867] },
  { name: "Delhi", position: [28.6139, 77.2090] },
  { name: "Mumbai", position: [19.0760, 72.8777] },
  { name: "Bengaluru", position: [12.9716, 77.5946] },
  { name: "Chennai", position: [13.0827, 80.2707] },
  { name: "Kolkata", position: [22.5726, 88.3639] }
];
export const LAYERS = [
  { key: "predicted_aqi", label: "24-hour predicted AQI proxy", unit: "AQI proxy" },
  { key: "current_aqi", label: "AQI proxy at input time", unit: "AQI proxy" },
  ...[["pm25", "PM2.5"], ["pm10", "PM10"], ["no2", "NO₂"], ["so2", "SO₂"], ["co", "CO"], ["o3", "O₃"]].map(([key, label]) => ({key, label, unit: "µg/m³"}))
];
export const BANDS = [
  ["Good", 0, 50, "#32ad7e"], ["Satisfactory", 51, 100, "#8bb64b"],
  ["Moderate", 101, 200, "#e2ad37"], ["Poor", 201, 300, "#ec853e"],
  ["Very poor", 301, 400, "#db6261"], ["Severe", 401, 500, "#a64d76"]
];
export const UNKNOWN_COLOR = "#94a3b8";
export const POLLUTANT_COLOR = "#16877e";
export const MAP_REFRESH_MS = 300000;
export const HISTORY_LIMIT = 48;
export const MAX_TIMELINE_RECORDS = 24;
const HOUR_MS = 3600000;
export function isAqiLayer(key) { return key === "predicted_aqi" || key === "current_aqi"; }
export function layerValue(record, key) {
  if (!record || !LAYERS.some(layer => layer.key === key)) return null;
  const value = isAqiLayer(key) ? record[key] : record.measurements?.[key];
  return Number.isFinite(value) && value >= 0 && (!isAqiLayer(key) || value <= 500) ? value : null;
}
export function timestamp(value) {
  // Require an explicit time zone, rather than interpreting timestamps in local time.
  if (typeof value !== "string" || !/(?:Z|[+-]\d{2}:\d{2})$/i.test(value)) return NaN;
  return Date.parse(value);
}
export function forecastState(row, now = Date.now()) {
  if (row?.error) return "unavailable";
  const record = row?.forecast;
  if (!record) return "missing";
  if (row.name && record.city !== row.name) return "unavailable";
  const observed = timestamp(record.observed_at), target = timestamp(record.target_at);
  if (layerValue(record, "predicted_aqi") === null || !Number.isFinite(observed) || !Number.isFinite(target) || observed > now || target <= observed) return "unavailable";
  return now - observed > 6 * HOUR_MS || target <= now ? "stale" : "fresh";
}
export function eligibleValue(row, key, now = Date.now()) {
  return forecastState(row, now) === "fresh" ? layerValue(row.forecast, key) : null;
}
export function colorFor(value) {
  if (!Number.isFinite(value) || value < 0 || value > 500) return UNKNOWN_COLOR;
  return BANDS.find(band => value <= band[2])?.[3] || UNKNOWN_COLOR;
}
export function proportionalRadius(value, max) {
  // Area, not diameter, scales with the value. Minimum radius remains clickable.
  if (!Number.isFinite(value) || value < 0 || !Number.isFinite(max) || max <= 0) return 9;
  return Math.sqrt(81 + 819 * Math.min(value / max, 1));
}
export function comparisonRows(rows, key, selectedNames, now = Date.now()) {
  return rows.filter(row => selectedNames.includes(row.name)).map(row => ({
    city: row.name, value: eligibleValue(row, key, now), state: forecastState(row, now),
    current: eligibleValue(row, "current_aqi", now),
    observed_at: row.forecast?.observed_at, target_at: row.forecast?.target_at
  })).sort((a,b) => (b.value ?? -1) - (a.value ?? -1) || a.city.localeCompare(b.city));
}
export function timelineRecords(items, city, now = Date.now()) {
  if (!Array.isArray(items)) return [];
  const sorted = items.filter(record => record?.city === city && forecastState({forecast: record}, now) !== "unavailable")
    .slice().sort((a,b) => timestamp(b.observed_at) - timestamp(a.observed_at) || (Number(b.id) || 0) - (Number(a.id) || 0));
  const seen = new Set();
  return sorted.filter(record => {
    const key = timestamp(record.observed_at);
    if (seen.has(key)) return false;
    seen.add(key); return true;
  }).slice(0, MAX_TIMELINE_RECORDS).reverse();
}
export function nearestCity(latitude, longitude, cities = CITIES) {
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude) || Math.abs(latitude) > 90 || Math.abs(longitude) > 180) return null;
  const rad = deg => deg * Math.PI / 180;
  const result = cities.map(city => {
    const [lat, lon] = city.position;
    const a = Math.sin(rad(lat-latitude)/2)**2 + Math.cos(rad(latitude))*Math.cos(rad(lat))*Math.sin(rad(lon-longitude)/2)**2;
    return {name: city.name, distanceKm: 6371 * 2 * Math.asin(Math.sqrt(Math.max(0, Math.min(1,a))))};
  }).sort((a,b) => a.distanceKm-b.distanceKm);
  return result[0] || null;
}
