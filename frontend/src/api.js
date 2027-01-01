// Typed-by-convention client for the AirSense API (shapes: backend/app/schemas.py).
// One place for timeouts, retries, ETags and error normalisation.

export class ApiError extends Error {
  constructor(message, { status = 0, retryAfter = 0, cause } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfter = retryAfter;
    this.cause = cause;
  }
  get retryable() { return this.status === 0 || this.status === 429 || this.status >= 500; }
}

const sleep = (ms, signal) => new Promise((res, rej) => {
  const t = setTimeout(res, ms);
  signal?.addEventListener("abort", () => { clearTimeout(t); rej(new DOMException("Aborted", "AbortError")); }, { once: true });
});

/** fetch with a hard timeout that still honours the caller's AbortSignal. */
async function fetchWithTimeout(url, { signal, timeout = 15000, headers, method, body } = {}) {
  const ctl = new AbortController();
  const onAbort = () => ctl.abort();
  signal?.addEventListener("abort", onAbort, { once: true });
  const timer = setTimeout(() => ctl.abort(new DOMException("Timed out", "TimeoutError")), timeout);
  try {
    return await fetch(url, { signal: ctl.signal, headers, method, body });
  } catch (e) {
    if (signal?.aborted) throw new DOMException("Aborted", "AbortError");
    throw new ApiError(ctl.signal.reason?.name === "TimeoutError" ? "The server took too long to answer." : "Network problem. Check your connection.", { cause: e });
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onAbort);
  }
}

async function toError(r) {
  let detail = `Server returned ${r.status}`;
  try { detail = (await r.json()).detail || detail; } catch { /* not json */ }
  return new ApiError(typeof detail === "string" ? detail : "Request rejected.", { status: r.status, retryAfter: Number(r.headers.get("retry-after")) || 0 });
}

/** GET JSON, retrying transient failures (network, 429, 5xx) with backoff. */
async function getJson(url, { retries = 2, ...opts } = {}) {
  for (let attempt = 0; ; attempt++) {
    try {
      const r = await fetchWithTimeout(url, opts);
      if (r.ok) return await r.json();
      throw await toError(r);
    } catch (e) {
      if (e.name === "AbortError" || !(e instanceof ApiError) || !e.retryable || attempt >= retries) throw e;
      await sleep(Math.min(8000, (e.retryAfter || 0.6 * 2 ** attempt) * 1000), opts.signal);
    }
  }
}

const postJson = async (url, body) => {
  const r = await fetchWithTimeout(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw await toError(r);
  return r.json();
};

const q = (c) => `state=${encodeURIComponent(c.state)}&city=${encodeURIComponent(c.city)}`;

export const api = {
  /** Conditional snapshot fetch: resolves {notModified:true} on 304. No retries: the poller owns scheduling. */
  async snapshot({ etag, signal } = {}) {
    const r = await fetchWithTimeout("/api/snapshot", { signal, timeout: 25000, headers: etag ? { "If-None-Match": etag } : undefined });
    if (r.status === 304) return { notModified: true, etag };
    if (!r.ok) throw await toError(r);
    return { data: await r.json(), etag: r.headers.get("etag") };
  },
  city: (c, signal) => getJson(`/api/city?${q(c)}`, { signal }),
  forecast: (c, signal) => getJson(`/api/forecast?${q(c)}`, { signal, retries: 1 }),
  history: (c, signal) => getJson(`/api/history?${q(c)}`, { signal, retries: 1 }),
  lookup: (name, signal) => getJson(`/api/lookup?q=${encodeURIComponent(name)}`, { signal, retries: 0 }),
  nearest: (lat, lon, signal) => getJson(`/api/nearest?lat=${lat.toFixed(2)}&lon=${lon.toFixed(2)}`, { signal, retries: 0 }),
  insights: (c, profile, signal) => getJson(`/api/insights?${q(c)}&profile=${profile}`, { signal, retries: 1 }),
  replay: (signal) => getJson("/api/replay?hours=24", { signal, retries: 1 }),
  accuracy: (signal) => getJson("/api/accuracy", { signal, retries: 1, timeout: 30000 }),
  wind: (signal) => getJson("/api/wind", { signal, retries: 0 }),
  ask: (question, signal) => getJson(`/api/ask?q=${encodeURIComponent(question)}`, { signal, retries: 0 }),
  features: (signal) => getJson("/api/features", { signal, retries: 0 }),
  subscribe: (subscription, cities, threshold) => postJson("/api/push/subscribe", { subscription, cities, threshold }),
  stations: (signal) => getJson("/api/stations", { signal }),
  pushStatus: (endpoint) => postJson("/api/push/status", { endpoint }),
  setQuiet: (endpoint, start, end) => postJson("/api/push/quiet", { endpoint, start, end }),
  cancelSafe: (endpoint, city) => postJson("/api/push/safe/cancel", { endpoint, city }),
  testPush: (subscription) => postJson("/api/push/test", { subscription }),
  watchSafe: (subscription, city, max_aqi) => postJson("/api/push/safe", { subscription, city, max_aqi }),
  unsubscribe: (endpoint) => postJson("/api/push/unsubscribe", { endpoint }),
  forget: (endpoint) => postJson("/api/push/forget", { endpoint }),
  health: (signal) => getJson("/api/health", { signal, retries: 0 }),
};
