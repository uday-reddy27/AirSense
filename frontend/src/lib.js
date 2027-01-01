import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { bandAdvice, bandName, readLang } from "./i18n";

export { api };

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

/** Poll the snapshot with ETag revalidation; pauses while the tab is hidden. */
export function useSnapshot(intervalMs = 60000) {
  const [state, setState] = useState({ data: null, error: null, loading: true, lastCheck: null });
  const [connected, setConnected] = useState(true);
  const [online, setOnline] = useState(() => navigator.onLine !== false);
  const [checking, setChecking] = useState(false);
  const now = useRef(() => {});
  const etag = useRef(null);
  const gotData = useRef(false);

  useEffect(() => {
    let alive = true;
    let timer;
    const ctl = new AbortController();

    async function tick() {
      if (document.hidden) { schedule(); return; }
      try {
        const res = await api.snapshot({ etag: etag.current, signal: ctl.signal });
        if (res.notModified) {
          if (alive) setState((s) => ({ ...s, lastCheck: Date.now(), error: null }));
        } else {
          etag.current = res.etag;
          gotData.current = true;
          if (alive) setState({ data: res.data, error: null, loading: false, lastCheck: Date.now() });
        }
      } catch (e) {
        if (alive && e.name !== "AbortError") setState((s) => ({ ...s, error: e.message, loading: false }));
      }
      schedule();
    }
    // Until the first data arrives, retry every 5 s so the page fills in as soon as the server is ready.
    function schedule() { if (alive) timer = setTimeout(tick, gotData.current ? intervalMs : 5000); }
    function onVisible() { if (!document.hidden) { clearTimeout(timer); tick(); } }

    now.current = async () => { clearTimeout(timer); setChecking(true); await tick(); if (alive) setChecking(false); };
    const onOnline = () => { setOnline(true); now.current(); };
    const onOffline = () => setOnline(false);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    tick();
    // The server announces each new data set, so the page updates without waiting for the next poll.
    const stream = "EventSource" in window ? new EventSource("/api/stream") : null;
    stream?.addEventListener("snapshot", () => { if (gotData.current && !document.hidden) { clearTimeout(timer); tick(); } });
    stream?.addEventListener("open", () => setConnected(true));
    stream?.addEventListener("error", () => setConnected(false));
    document.addEventListener("visibilitychange", onVisible);
    return () => { alive = false; window.removeEventListener("online", onOnline); window.removeEventListener("offline", onOffline); stream?.close(); ctl.abort(); clearTimeout(timer); document.removeEventListener("visibilitychange", onVisible); };
  }, [intervalMs]);

  const refresh = useCallback(() => now.current(), []);
  // A failed request matters more than the event stream, which reconnects by itself.
  const connection = !online ? "offline" : connected && !state.error ? "live" : "reconnecting";
  return { ...state, connection, checking, refresh };
}

/** Stored hourly readings, fetched again whenever a new data set arrives. */
export function useFrames(stamp) {
  const [frames, setFrames] = useState([]);
  useEffect(() => {
    if (!stamp) return;
    const ctl = new AbortController();
    let timer;
    // A server that has just restarted (or a sleeping database) can answer with nothing: ask again a few times.
    const load = (tries) => {
      const again = () => { if (!ctl.signal.aborted && tries > 0) timer = setTimeout(() => load(tries - 1), 15000); };
      api.replay(ctl.signal).then((r) => { if (r.frames?.length) setFrames(r.frames); else again(); }).catch(again);
    };
    load(4);
    return () => { ctl.abort(); clearTimeout(timer); };
  }, [stamp]);
  return frames;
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
  // Another open tab changed the saved cities or threshold: follow it.
  useEffect(() => {
    const onStorage = (e) => {
      if (e.key === "airsense-favs") setFavs(read("airsense-favs", []));
      if (e.key === "airsense-threshold") setThreshold(read("airsense-threshold", 200));
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);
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

function wrap(g, text, width) {
  const lines = [""];
  for (const word of text.split(" ")) {
    const next = lines[lines.length - 1] ? `${lines[lines.length - 1]} ${word}` : word;
    if (g.measureText(next).width > width && lines[lines.length - 1]) lines.push(word);
    else lines[lines.length - 1] = next;
  }
  return lines;
}

/** Draw a 1200x630 share card for a city and share it (or download it). */
export async function shareCity(city) {
  const b = band(city.aqi);
  const lang = readLang();
  const cv = document.createElement("canvas");
  cv.width = 1200; cv.height = 630;
  const g = cv.getContext("2d");
  g.fillStyle = "#0a0e1a"; g.fillRect(0, 0, 1200, 630);
  const grad = g.createRadialGradient(950, 120, 20, 950, 120, 700);
  grad.addColorStop(0, b.color + "88"); grad.addColorStop(1, "#0a0e1a00");
  g.fillStyle = grad; g.fillRect(0, 0, 1200, 630);
  g.fillStyle = "#eef2ff"; g.font = "700 76px system-ui, sans-serif"; g.fillText(city.city, 70, 130);
  g.fillStyle = "#8b95b0"; g.font = "400 34px system-ui, sans-serif"; g.fillText(city.state + (city.source === "modelled" ? " · modelled estimate" : ""), 70, 180);
  g.fillStyle = b.color; g.font = "700 230px system-ui, sans-serif"; g.fillText(String(city.aqi ?? "–"), 70, 390);
  g.fillStyle = "#eef2ff"; g.font = "600 52px system-ui, sans-serif"; g.fillText(`${bandName(b.label, lang)} · India AQI`, 70, 460);
  g.font = "400 30px system-ui, sans-serif";
  wrap(g, bandAdvice(b.label, city.advice || "", lang), 1060).slice(0, 2).forEach((line, i) => g.fillText(line, 70, 508 + i * 40));
  g.fillStyle = "#8b95b0"; g.font = "400 28px system-ui, sans-serif"; g.fillText("AirSense · " + new Date().toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }), 70, 592);
  const url = `${location.origin}/#/${encodeURIComponent(city.state)}/${encodeURIComponent(city.city)}`;
  const text = `${city.city}: AQI ${city.aqi} (${b.label}) on AirSense`;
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

/** Run an async loader whenever `deps` change; aborts stale requests. */
export function useAsync(load, deps) {
  const [state, setState] = useState({ status: "loading" });
  const run = useCallback(() => {
    const ctl = new AbortController();
    setState({ status: "loading" });
    load(ctl.signal).then(
      (data) => !ctl.signal.aborted && setState({ status: "ok", data }),
      (error) => error.name !== "AbortError" && setState({ status: "error", error }),
    );
    return () => ctl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(run, [run]);
  return { ...state, retry: run };
}

const keyBytes = (b64) => Uint8Array.from(atob((b64 + "=".repeat((4 - (b64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));

const sameBytes = (buffer, bytes) => {
  if (!buffer) return true; // browser does not expose it
  const old = new Uint8Array(buffer);
  return old.length === bytes.length && old.every((v, i) => v === bytes[i]);
};

async function subscription(vapidKey) {
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
    throw new Error("This browser can't receive push alerts. On iPhone, add AirSense to your Home Screen and open it from there.");
  }
  if ((await Notification.requestPermission()) !== "granted") throw new Error("Notification permission was not granted.");
  const reg = await navigator.serviceWorker.ready;
  const key = keyBytes(vapidKey);
  let sub = await reg.pushManager.getSubscription();
  // A subscription made with an older server key is rejected by the push service.
  if (sub && !sameBytes(sub.options?.applicationServerKey, key)) { await sub.unsubscribe(); sub = null; }
  sub ||= await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
  return sub.toJSON();
}

/** Alerts and early warnings for the saved cities, delivered with the site closed. */
export async function enablePush(vapidKey, cities, threshold) {
  await api.subscribe(await subscription(vapidKey), cities, threshold);
}

/** One-time "it's safe now" alert for one city. */
export async function watchSafe(vapidKey, cityId, maxAqi) {
  await api.watchSafe(await subscription(vapidKey), cityId, maxAqi);
}

/** Sends one notification to this device and explains any failure. */
export async function testPush(vapidKey) {
  const { ok, status } = await api.testPush(await subscription(vapidKey));
  if (ok) return "Sent. It should appear in a few seconds. If not, allow notifications for your browser in the device settings.";
  if (status === 401 || status === 403) return "The push service rejected the server's keys. Check that the two VAPID keys on the server are a pair.";
  if (status === 404 || status === 410) {
    await (await (await navigator.serviceWorker.ready).pushManager.getSubscription())?.unsubscribe();
    return "This device's subscription had expired. Tap the test button again.";
  }
  return `The notification could not be sent (status ${status}).`;
}

/** This device's push endpoint, without asking for any permission. */
export async function currentEndpoint() {
  const sub = await (await navigator.serviceWorker?.getRegistration())?.pushManager?.getSubscription();
  return sub?.endpoint || null;
}

/** Removes what this site keeps about this browser: server alert rows, the push
 * subscription and saved settings. The server goes first, so a failure leaves
 * the endpoint in place and the button can be tried again. */
export async function forgetMe() {
  const sub = await (await navigator.serviceWorker?.getRegistration())?.pushManager?.getSubscription();
  if (sub) {
    await api.forget(sub.endpoint);
    await sub.unsubscribe();
  }
  try {
    Object.keys(localStorage).filter((k) => k.startsWith("airsense-")).forEach((k) => localStorage.removeItem(k));
  } catch { /* private mode */ }
}

/** Stops saved-city alerts. The browser subscription stays for one-time alerts. */
export async function disablePush() {
  const sub = await (await navigator.serviceWorker?.getRegistration())?.pushManager.getSubscription();
  if (sub) await api.unsubscribe(sub.endpoint);
}
