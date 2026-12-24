// Sends screen crashes to the server log, at most a few per visit.
let left = 3;

export function reportError(error) {
  if (!error || error.name === "AbortError" || left <= 0) return;
  left -= 1;
  const body = JSON.stringify({
    message: String(error.message || error).slice(0, 300),
    stack: String(error.stack || "").slice(0, 2000),
    page: (location.pathname + location.hash).slice(0, 200),
  });
  fetch("/api/client-error", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true }).catch(() => {});
}

export function watchErrors() {
  window.addEventListener("error", (e) => reportError(e.error));
  window.addEventListener("unhandledrejection", (e) => reportError(e.reason));
}
