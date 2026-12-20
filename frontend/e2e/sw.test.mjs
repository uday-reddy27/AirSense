// Runs public/sw.js against a fake Response that, like the real one, forbids clone() after the body is read.
import { readFileSync } from "node:fs";
import vm from "node:vm";
import assert from "node:assert/strict";

class FakeResponse {
  constructor(body, ok = true) { this.body = body; this.ok = ok; this.bodyUsed = false; }
  clone() { if (this.bodyUsed) throw new TypeError("Failed to execute 'clone' on 'Response': Response body is already used"); return new FakeResponse(this.body, this.ok); }
  async text() { this.bodyUsed = true; return this.body; }
  static error() { return new FakeResponse("", false); }
}

const handlers = {}, stored = new Map(), unhandled = [];
process.on("unhandledRejection", (e) => unhandled.push(e));
const sandbox = {
  self: { addEventListener: (t, h) => (handlers[t] = h), skipWaiting() {}, clients: { claim() {} } },
  location: { origin: "https://x.test" },
  caches: { open: async () => { await new Promise((r) => setTimeout(r, 5)); return ({ put: async (req, res) => { stored.set(req.url, res); }, addAll: async () => {} }); }, match: async (req) => stored.get(req.url), keys: async () => [], delete: async () => true },
  fetch: async () => new FakeResponse("{}"),
  Response: FakeResponse, URL, Promise, console,
};
vm.runInNewContext(readFileSync(new URL("../public/sw.js", import.meta.url), "utf8"), sandbox);

async function request(path) {
  let answer;
  handlers.fetch({ request: { method: "GET", url: `https://x.test${path}` }, respondWith: (p) => (answer = p) });
  const res = await answer;
  await res.text(); // the page reads the body right away, before any cache write finishes
  await new Promise((r) => setTimeout(r, 20));
  return res;
}

for (const path of ["/api/snapshot", "/assets/app.js", "/"]) await request(path);
assert.deepEqual(unhandled, [], "service worker must not throw while caching");
assert.ok(stored.has("https://x.test/api/snapshot"), "snapshot is cached for offline use");
console.log("sw: OK");
