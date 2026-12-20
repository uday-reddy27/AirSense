import { useEffect, useRef, useState } from "react";

export const SCALE = [
  { max: 50, label: "Good", color: "#2fd27a" },
  { max: 100, label: "Satisfactory", color: "#a6d93f" },
  { max: 200, label: "Moderate", color: "#f5c518" },
  { max: 300, label: "Poor", color: "#ff8a1f" },
  { max: 400, label: "Very Poor", color: "#f0384a" },
  { max: 500, label: "Severe", color: "#a1264f" },
];

export function band(aqi) {
  if (aqi == null) return { label: "No data", color: "#64748b" };
  return SCALE.find((b) => aqi <= b.max) || SCALE[SCALE.length - 1];
}

/** Text-safe version of an AQI colour: darkened in the light theme for contrast. */
export const ink = (color) => `color-mix(in srgb, ${color}, #000 var(--ink-amt))`;

export function timeAgo(iso) {
  if (!iso) return "unknown";
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const h = Math.round(mins / 60);
  return h < 24 ? `${h} h ago` : `${Math.round(h / 24)} d ago`;
}

export const cityKey = (c) => `${c.state}/${c.city}`;

async function getJson(url, signal) {
  const r = await fetch(url, { signal });
  if (!r.ok) {
    let detail = `${r.status}`;
    try { detail = (await r.json()).detail || detail; } catch { /* not json */ }
    throw new Error(detail);
  }
  return r.json();
}

export const api = {
  city: (c, s) => getJson(`/api/city?state=${encodeURIComponent(c.state)}&city=${encodeURIComponent(c.city)}`, s),
  history: (c, s) => getJson(`/api/history?state=${encodeURIComponent(c.state)}&city=${encodeURIComponent(c.city)}`, s),
  forecast: (c, s) => getJson(`/api/forecast?state=${encodeURIComponent(c.state)}&city=${encodeURIComponent(c.city)}`, s),
};

/** Poll the snapshot with ETag revalidation; pauses while the tab is hidden. */
export function useSnapshot(intervalMs = 60000) {
  const [state, setState] = useState({ data: null, error: null, loading: true, lastCheck: null });
  const etag = useRef(null);
  const gotData = useRef(false);

  useEffect(() => {
    let alive = true;
    let timer;
    const ctl = new AbortController();

    async function tick() {
      if (document.hidden) { schedule(); return; }
      try {
        const headers = etag.current ? { "If-None-Match": etag.current } : {};
        const r = await fetch("/api/snapshot", { headers, signal: ctl.signal });
        if (r.status === 304) {
          if (alive) setState((s) => ({ ...s, lastCheck: Date.now(), error: null }));
        } else if (r.ok) {
          etag.current = r.headers.get("etag");
          const data = await r.json();
          gotData.current = true;
          if (alive) setState({ data, error: null, loading: false, lastCheck: Date.now() });
        } else {
          let msg = `Server returned ${r.status}`;
          try { msg = (await r.json()).detail || msg; } catch { /* ignore */ }
          throw new Error(msg);
        }
      } catch (e) {
        if (alive && e.name !== "AbortError") setState((s) => ({ ...s, error: e.message, loading: false }));
      }
      schedule();
    }
    // Until the first data arrives, retry every 5 s so the page fills in as soon as the server is ready.
    function schedule() { if (alive) timer = setTimeout(tick, gotData.current ? intervalMs : 5000); }
    function onVisible() { if (!document.hidden) { clearTimeout(timer); tick(); } }

    tick();
    document.addEventListener("visibilitychange", onVisible);
    return () => { alive = false; ctl.abort(); clearTimeout(timer); document.removeEventListener("visibilitychange", onVisible); };
  }, [intervalMs]);

  return state;
}

/** Tween a number toward `target` (respects reduced-motion). */
export function useCountUp(target, ms = 700) {
  const [v, setV] = useState(target ?? 0);
  const from = useRef(target ?? 0);
  useEffect(() => {
    if (target == null) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { setV(target); from.current = target; return; }
    const start = performance.now();
    const a = from.current;
    let raf;
    const step = (now) => {
      const p = Math.min(1, (now - start) / ms);
      const eased = 1 - Math.pow(1 - p, 3);
      setV(Math.round(a + (target - a) * eased));
      if (p < 1) raf = requestAnimationFrame(step); else from.current = target;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);
  return v;
}

const read = (k, d) => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } };
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } };

/** Saved cities and alert threshold, kept in localStorage (per browser). */
export function usePrefs() {
  const [favs, setFavs] = useState(() => read("airsense-favs", []));
  const [threshold, setThreshold] = useState(() => read("airsense-threshold", 200));
  useEffect(() => write("airsense-favs", favs), [favs]);
  useEffect(() => write("airsense-threshold", threshold), [threshold]);
  const toggle = (id) => setFavs((f) => (f.includes(id) ? f.filter((x) => x !== id) : [...f, id].slice(-12)));
  return { favs, toggle, threshold, setThreshold };
}

/** Which saved cities have just crossed the threshold (rising edge only, so no repeat spam). */
export function crossings(cities, favs, threshold, prev) {
  const hits = [];
  for (const c of cities) {
    if (!favs.includes(c.id) || c.aqi == null) continue;
    const was = prev.get(c.id);
    if (was !== undefined && was < threshold && c.aqi >= threshold) hits.push(c);
    prev.set(c.id, c.aqi);
  }
  return hits;
}

export async function notify(title, body) {
  try {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    const reg = await navigator.serviceWorker?.getRegistration();
    if (reg) reg.showNotification(title, { body, icon: "/icon-192.png", tag: title });
    else new Notification(title, { body, icon: "/icon-192.png" });
  } catch { /* notifications are best-effort */ }
}

/** Draw a 1200x630 share card for a city and share it (or download it). */
export async function shareCity(city) {
  const b = band(city.aqi);
  const cv = document.createElement("canvas");
  cv.width = 1200; cv.height = 630;
  const g = cv.getContext("2d");
  g.fillStyle = "#0a0e1a"; g.fillRect(0, 0, 1200, 630);
  const grad = g.createRadialGradient(950, 120, 20, 950, 120, 700);
  grad.addColorStop(0, b.color + "88"); grad.addColorStop(1, "#0a0e1a00");
  g.fillStyle = grad; g.fillRect(0, 0, 1200, 630);
  g.fillStyle = "#eef2ff"; g.font = "700 76px system-ui, sans-serif"; g.fillText(city.city, 70, 170);
  g.fillStyle = "#8b95b0"; g.font = "400 34px system-ui, sans-serif"; g.fillText(city.state + (city.source === "modelled" ? " · modelled estimate" : ""), 70, 225);
  g.fillStyle = b.color; g.font = "700 230px system-ui, sans-serif"; g.fillText(String(city.aqi ?? "–"), 70, 470);
  g.fillStyle = "#eef2ff"; g.font = "600 52px system-ui, sans-serif"; g.fillText(`${b.label} · India AQI`, 70, 545);
  g.fillStyle = "#8b95b0"; g.font = "400 28px system-ui, sans-serif"; g.fillText("AirSense · " + new Date().toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }), 70, 592);
  const url = `${location.origin}/#/${encodeURIComponent(city.state)}/${encodeURIComponent(city.city)}`;
  const text = `${city.city}: AQI ${city.aqi} (${b.label}) right now`;
  const blob = await new Promise((r) => cv.toBlob(r, "image/png"));
  const file = blob && new File([blob], `airsense-${city.city}.png`, { type: "image/png" });
  try {
    if (file && navigator.canShare?.({ files: [file] })) { await navigator.share({ files: [file], text, url }); return "shared"; }
    if (navigator.share) { await navigator.share({ text, url }); return "shared"; }
  } catch (e) { if (e.name === "AbortError") return "cancelled"; }
  try { await navigator.clipboard.writeText(`${text} ${url}`); return "copied"; } catch { /* fall through */ }
  if (blob) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = file.name; a.click(); return "downloaded"; }
  return "failed";
}
