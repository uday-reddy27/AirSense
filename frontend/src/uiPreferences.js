// Presentation-only preferences. No credentials, API responses or free-text locations.
export const THEME_KEY = "airsense.theme.v2";
export const CITY_KEY = "airsense.city.v2";
export const THEMES = ["system", "light", "dark"];
export const TRAINED_CITIES = ["Hyderabad", "Delhi", "Mumbai", "Bengaluru", "Chennai", "Kolkata"];

export function readPreference(storage, key, allowed, fallback) {
  try {
    const value = storage?.getItem(key);
    return allowed.includes(value) ? value : fallback;
  } catch {
    return fallback;
  }
}

export function writePreference(storage, key, value, allowed) {
  if (!allowed.includes(value)) return false;
  try {
    if (!storage) return false;
    storage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

export function resolveTheme(preference, systemDark) {
  return preference === "dark" || (preference !== "light" && systemDark) ? "dark" : "light";
}

export function canonicalCity(value) {
  const parts = value.trim().split(",");
  const name = parts[0].trim().toLowerCase();
  const country = parts.length === 2 ? parts[1].trim().toLowerCase() : "";
  if (parts.length > 2 || !["", "in", "india"].includes(country)) return null;
  return TRAINED_CITIES.find(city => city.toLowerCase() === name) || null;
}

export function cacheLabel(status) {
  switch (status) {
    case "provider": return "Provider response";
    case "fresh-cache": return "Cached response";
    case "stale-cache": return "Stale cached response";
    default: return null;
  }
}

export function browserStorage() {
  try { return window.localStorage; } catch { return null; }
}
