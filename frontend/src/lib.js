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
