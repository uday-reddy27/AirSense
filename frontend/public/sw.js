// AirSense service worker: app shell offline, network-first for data.
const CACHE = "airsense-v2";
const SHELL = ["/", "/favicon.svg", "/manifest.webmanifest", "/icon-192.png"];

// Clone synchronously: once the page starts reading the body, clone() would throw.
function remember(request, response) {
  const copy = response.clone();
  caches.open(CACHE).then((c) => c.put(request, copy)).catch(() => {});
}

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const { request } = e;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== location.origin) return; // map tiles etc. go straight to network
  if (url.pathname.startsWith("/api/")) {
    // Fresh data when online; last good answer when offline.
    e.respondWith(fetch(request).then((r) => { if (r.ok && url.pathname === "/api/snapshot") remember(request, r); return r; }).catch(() => caches.match(request).then((r) => r || Response.error())));
    return;
  }
  e.respondWith(
    fetch(request).then((r) => { if (r.ok) remember(request, r); return r; }).catch(() => caches.match(request).then((r) => r || caches.match("/")))
  );
});
