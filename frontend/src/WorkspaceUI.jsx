import React, { useEffect, useState } from "react";
import { Sun, Moon, Monitor, Activity, Database, AlertTriangle } from "lucide-react";
import { browserStorage, readPreference, writePreference, resolveTheme, THEMES, THEME_KEY, cacheLabel } from "./uiPreferences";

export function useThemePreference() {
  const [preference, setPreference] = useState(() => readPreference(browserStorage(), THEME_KEY, THEMES, "system"));
  const [systemDark, setSystemDark] = useState(() => window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false);
  useEffect(() => {
    const media = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (!media) return;
    const update = event => setSystemDark(event.matches);
    update(media);
    if (media.addEventListener) media.addEventListener("change", update);
    else media.addListener(update);
    return () => {
      if (media.removeEventListener) media.removeEventListener("change", update);
      else media.removeListener(update);
    };
  }, []);
  const resolved = resolveTheme(preference, systemDark);
  useEffect(() => {
    document.documentElement.dataset.theme = resolved;
  }, [resolved]);
  function change(next) {
    if (!THEMES.includes(next)) return;
    setPreference(next);
    writePreference(browserStorage(), THEME_KEY, next, THEMES);
  }
  return { preference, change };
}

export function ThemeControl({ theme }) {
  const Icon = theme.preference === "dark" ? Moon : theme.preference === "light" ? Sun : Monitor;
  return <label className="theme-control">
    <Icon size={17} aria-hidden="true" />
    <span className="sr-only">Color theme</span>
    <select aria-label="Color theme" value={theme.preference} onChange={event => theme.change(event.target.value)}>
      <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
    </select>
  </label>;
}

export function LoadingCards({ label = "Loading environmental data…", count = 3 }) {
  return <div className="loading-region" role="status" aria-live="polite">
    <p className="loading-label"><Activity size={16} aria-hidden="true" />{label}</p>
    <div className="loading-grid" aria-hidden="true">
      {Array.from({ length: count }, (_, index) => <div className="panel skeleton-card" key={index}>
        <div className="skeleton-line short" /><div className="skeleton-line large" />
        <div className="skeleton-line" /><div className="skeleton-line medium" />
      </div>)}
    </div>
  </div>;
}

export function ObservationStatus({ observation }) {
  if (!observation) return null;
  const status = observation.cache_status;
  const label = observation.source === "demo" ? "Simulated response" : cacheLabel(status);
  if (!label) return null;
  const Icon = status === "stale-cache" ? AlertTriangle : status === "fresh-cache" ? Database : Activity;
  return <span className={`data-chip ${status === "stale-cache" ? "data-chip-warning" : ""}`}>
    <Icon size={14} aria-hidden="true" /> {label}
  </span>;
}
