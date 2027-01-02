import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Moon, Sun, Search as SearchIcon, AlertTriangle, Bell, BellOff, Star, LocateFixed } from "lucide-react";
import Logo from "./components/Logo";
import Gauge from "./components/Gauge";
import Rankings from "./components/Rankings";
import CityPanel from "./components/CityPanel";
import Search from "./components/Search";
import Compare from "./components/Compare";
import Guide from "./components/Guide";
import Ask from "./components/Ask";
import Accuracy from "./components/Accuracy";
import Home from "./components/Home";
import TabBar from "./components/TabBar";
import PushToggle from "./components/PushToggle";
import Alerts from "./components/Alerts";
import Toasts from "./components/Toasts";
import ErrorBoundary from "./components/ErrorBoundary";
import StatusBar from "./components/StatusBar";
import Watchlist from "./components/Watchlist";
import Movers from "./components/Movers";
import Footer from "./components/Footer";
import { PAGES, readPage } from "./site";
import { changedCount } from "./live";
import { SCALE, api, band, cityKey, crossings, ink, notify, timeAgo, usePrefs, useFrames, useSnapshot } from "./lib";

const LiveMap = lazy(() => import("./components/LiveMap"));
const Page = lazy(() => import("./components/Pages"));

function readHash() {
  const m = decodeURIComponent(location.hash).match(/^#\/(.+?)\/(.+)$/);
  return m ? `${m[1]}/${m[2]}` : null;
}

function useTheme() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme || "dark");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("airsense-theme", theme); } catch { /* private mode */ }
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#0d1117" : "#eef0f2");
  }, [theme]);
  return [theme, () => setTheme((t) => (t === "dark" ? "light" : "dark"))];
}

const THIN_COVERAGE = 50; // measured cities needed before rating the whole country

function coverage(data) {
  const n = data.national;
  if (data.source === "cpcb") {
    const modelled = n.modelled_cities;
    return `${n.measured_cities} cities measured by ${n.stations} stations` + (modelled ? ` plus ${modelled} modelled` : "");
  }
  return data.source === "sample" ? `${n.cities} sample cities` : `${n.cities} modelled cities`;
}

/** True once the element has been near the screen. Keeps the map unloaded until it is wanted. */
function useSeen() {
  const [seen, setSeen] = useState(false);
  const ref = useCallback((node) => {
    if (!node) return;
    if (!("IntersectionObserver" in window)) { setSeen(true); return; }
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) { setSeen(true); io.disconnect(); }
    }, { rootMargin: "300px" });
    io.observe(node);
  }, []);
  return [ref, seen];
}

function Stat({ label, value, sub, color }) {
  return (
    <div className="stat" style={color ? { "--c": color } : undefined}>
      <span className="stat-label">{label}</span>
      <strong className="stat-value" >{value}</strong>
      {sub && <span className="stat-sub">{sub}</span>}
    </div>
  );
}

export default function App() {
  const { data, error, loading, connection, checking, refresh } = useSnapshot(60000);
  const frames = useFrames(data?.fetched_at);
  const [changed, setChanged] = useState(0);
  const lastAqi = useRef(new Map());
  const [theme, toggleTheme] = useTheme();
  const [selKey, setSelKey] = useState(readHash);
  const [searchOpen, setSearchOpen] = useState(false);
  // Which screen a phone is showing. Wider screens show every section.
  const [view, setView] = useState("home");
  const [mapRef, mapSeen] = useSeen();
  // An information page (About, Privacy...) replaces the dashboard, which stays mounted but hidden.
  const [page, setPage] = useState(readPage);
  const leavePage = useCallback(() => {
    if (!readPage()) return;
    history.pushState("", document.title, "/" + location.search);
    setPage(null);
  }, []);
  const showView = useCallback((v) => { leavePage(); setView(v); window.scrollTo(0, 0); }, [leavePage]);
  const goTo = (id) => { showView("home"); setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: "smooth" }), 50); };
  useEffect(() => {
    document.title = page ? `${PAGES[page] || "Page not found"} · AirSense` : "AirSense · Live air quality across India";
    if (page) window.scrollTo(0, 0);
  }, [page]);
  const screen = (name) => ({ "data-screen": name, "data-active": view === name });
  const [, force] = useState(0);
  const prefs = usePrefs();
  const [alerts, setAlerts] = useState([]);
  const prevAqi = useRef(new Map());
  const [toasts, setToasts] = useState([]);
  const [compareIds, setCompareIds] = useState([]);
  const [locating, setLocating] = useState(false);
  const [perm, setPerm] = useState(() => ("Notification" in window ? Notification.permission : "unsupported"));

  // Re-render every 30 s so "x min ago" labels stay honest between polls.
  useEffect(() => { const id = setInterval(() => force((n) => n + 1), 30000); return () => clearInterval(id); }, []);

  useEffect(() => {
    const onHash = () => { setSelKey(readHash()); setPage(readPage()); };
    window.addEventListener("hashchange", onHash);
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearchOpen(true); }
      else if (e.key === "/" && !/input|textarea/i.test(document.activeElement?.tagName)) { e.preventDefault(); setSearchOpen(true); }
    };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("hashchange", onHash); window.removeEventListener("keydown", onKey); };
  }, []);

  const cities = data?.cities ?? [];
  // Towns found through search that have no station; monitored cities always win.
  const [extras, setExtras] = useState([]);
  const allCities = useMemo(() => [...cities, ...extras.filter((e) => !cities.some((c) => c.id === e.id))], [cities, extras]);
  const addExtra = useCallback((c) => setExtras((x) => [...x.filter((e) => e.id !== c.id), c]), []);
  // Reloading a link (or a saved star) for a looked-up town fetches it again, once.
  const tried = useRef(new Set());
  const restore = useCallback((id) => {
    if (!id || tried.current.has(id)) return;
    tried.current.add(id);
    api.lookup(id.slice(id.indexOf("/") + 1)).then((c) => c.id === id && addExtra(c)).catch(() => {});
  }, [addExtra]);
  const selected = useMemo(() => allCities.find((c) => cityKey(c) === selKey) || null, [allCities, selKey]);

  useEffect(() => {
    if (!cities.length) return;
    [selKey, ...prefs.favs].forEach((id) => { if (id && !allCities.some((c) => c.id === id)) restore(id); });
  }, [cities.length, selKey, prefs.favs, allCities, restore]);

  useEffect(() => {
    if (!cities.length) return;
    setChanged(changedCount(lastAqi.current, cities));
    lastAqi.current = new Map(cities.map((c) => [c.id, c.aqi]));
  }, [data]);

  // Alert when a saved city rises past the threshold (only while the app is open).
  useEffect(() => {
    if (!cities.length) return;
    const hits = crossings(cities, prefs.favs, prefs.threshold, prevAqi.current);
    if (!hits.length) return;
    setAlerts((a) => [...hits.map((c) => `${c.city} reached AQI ${c.aqi} (${band(c.aqi).label})`), ...a].slice(0, 3));
    hits.forEach((c) => notify(`${c.city}: AQI ${c.aqi}`, `${band(c.aqi).label}. ${c.advice}`));
  }, [cities, prefs.favs, prefs.threshold]);

  const select = useCallback((c) => { location.hash = `#/${encodeURIComponent(c.state)}/${encodeURIComponent(c.city)}`; }, []);
  const toast = useCallback((text, kind) => {
    const id = Math.random().toString(36).slice(2);
    setToasts((t) => [...t.slice(-2), { id, text, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 5000);
  }, []);
  const dismissToast = (id) => setToasts((t) => t.filter((x) => x.id !== id));

  const toggleCompare = (id) => setCompareIds((ids) => {
    if (ids.includes(id)) return ids.filter((x) => x !== id);
    if (ids.length >= 3) { toast("You can compare up to three cities."); return ids; }
    return [...ids, id];
  });
  const compared = useMemo(() => compareIds.map((id) => allCities.find((c) => c.id === id)).filter(Boolean), [compareIds, allCities]);

  const nearMe = useCallback(() => {
    if (!("geolocation" in navigator)) { toast("Your browser can't share a location.", "err"); return; }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      async ({ coords }) => {
        try {
          const { city, distance_km } = await api.nearest(coords.latitude, coords.longitude);
          select(city);
          toast(`Closest city with data: ${city.city}, ${distance_km < 1 ? "<1" : Math.round(distance_km)} km away${city.source === "modelled" ? " (modelled estimate)" : ""}.`);
        } catch (e) {
          toast(e.status === 404 ? "No monitored city near you. Try the search." : e.message, "err");
        } finally { setLocating(false); }
      },
      (err) => { setLocating(false); toast(err.code === 1 ? "Location permission was denied." : "Couldn't get your location.", "err"); },
      { timeout: 10000, maximumAge: 300000 },
    );
  }, [toast, select]);

  const askPermission = async () => { if ("Notification" in window) setPerm(await Notification.requestPermission()); };
  const saved = useMemo(() => prefs.favs.map((id) => allCities.find((c) => c.id === id)).filter(Boolean), [prefs.favs, allCities]);

  const close = useCallback(() => { history.pushState("", document.title, (readPage() ? "/" : location.pathname) + location.search); setSelKey(null); setPage(null); }, []);

  // CPCB sometimes publishes only a handful of cities; an average of those says nothing about India.
  const thin = data?.source === "cpcb" && data.national.measured_cities < THIN_COVERAGE;
  const accent = band(selected ? selected.aqi : data?.national.aqi).color;
  useEffect(() => { document.documentElement.style.setProperty("--accent", accent); }, [accent]);

  const scored = cities.filter((c) => c.aqi != null);
  const measuredTimes = (data?.source === "cpcb" ? scored.filter((c) => c.source === "cpcb") : scored).map((c) => c.updated).filter(Boolean);
  const measuredAt = measuredTimes.length ? [...measuredTimes].sort().pop() : data?.fetched_at;
  const dataTime = data ? Date.parse(data.fetched_at) : Date.now();
  // Headline figures describe measured cities; modelled estimates only fill in when too few are measured.
  const measured = scored.filter((c) => c.source !== "modelled");
  const pool = measured.length >= 3 ? measured : scored;
  const over = pool.filter((c) => c.aqi >= prefs.threshold);
  const worst = pool[0];
  const best = pool.length ? pool[pool.length - 1] : null;
  const dist = SCALE.map((s, i) => {
    const lo = i === 0 ? -1 : SCALE[i - 1].max;
    return { ...s, n: pool.filter((c) => c.aqi > lo && c.aqi <= s.max).length };
  });

  return (
    <div className="app" data-view={page ? "page" : view}>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById(page ? "page" : "main")?.focus(); }}>Skip to content</a>
      <header className="top">
        <a className="brand" aria-label="AirSense home" href="/" onClick={(e) => { e.preventDefault(); close(); showView("home"); }}>
          <Logo />
          <span>AirSense</span>
        </a>
        <button className="search-btn" onClick={() => setSearchOpen(true)}>
          <SearchIcon size={16} aria-hidden />
          <span>Search any city</span>
          <kbd aria-hidden>⌘K</kbd>
        </button>
        <nav className="top-nav" aria-label="Main">
          <button onClick={() => goTo("map")}>Map</button>
          <button onClick={() => goTo("alerts")}>Alerts</button>
          <a href="#/about" aria-current={page === "about" ? "page" : undefined}>About</a>
          <a href="#/contact" aria-current={page === "contact" ? "page" : undefined}>Contact</a>
        </nav>
        <div className="top-right">
          <button className="icon-btn" onClick={nearMe} disabled={locating} aria-label="Show the city nearest to me" title="Near me"><LocateFixed size={18} className={locating ? "spin" : ""} /></button>
          <button className="icon-btn" onClick={toggleTheme} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </button>
        </div>
      </header>

      {!page && (
        <>
      {data?.source === "sample" && (
        <div className="banner" role="status">
          <AlertTriangle size={16} aria-hidden />
          <span><strong>Sample data.</strong> Set <code>DATA_GOV_API_KEY</code> on the server to show live CPCB readings.</span>
        </div>
      )}
      {data?.source === "modelled" && (
        <div className="banner" role="status">
          <AlertTriangle size={16} aria-hidden />
          <span><strong>Modelled estimates.</strong> {data.notice}</span>
        </div>
      )}
      {error && data && (
        <div className="banner err" role="alert">
          <AlertTriangle size={16} aria-hidden />
          <span>{data ? "Showing the last data we received. " : ""}{error}</span>
        </div>
      )}

      {alerts.map((a) => (
        <div className="banner err" role="alert" key={a}><AlertTriangle size={16} aria-hidden /><span>{a}</span><button className="link-btn" onClick={() => setAlerts((x) => x.filter((y) => y !== a))}>Dismiss</button></div>
      ))}

      <StatusBar state={connection} readingAt={measuredAt} changed={changed} checking={checking} onRefresh={refresh} />

        </>
      )}

      {page && <Suspense fallback={<div className="card skeleton" style={{ minHeight: 420 }} />}><Page name={page} /></Suspense>}

      <main id="main" tabIndex={-1} hidden={!!page}>
        {view !== "home" && <h1 className="sr-only">AirSense: live air quality in India</h1>}
        <section className="hero" {...screen("home")}>
          {data ? <Home cities={allCities} fallbackId={prefs.favs[0]} onOpen={select} /> : <div className="card skeleton" style={{ minHeight: 420 }} />}

          <div className="card india">
            <div className="india-head">
              <div>
                <h2>{thin ? "Too few stations to rate India" : data ? <>India is <span className="fill" style={{ "--c": band(data.national.aqi).color }}>{band(data.national.aqi).label.toLowerCase()}</span></> : (error ? "Waiting for live data…" : "Checking the air…")}</h2>
                <p className="muted">{thin ? `Only ${data.national.measured_cities} cities are reporting right now, so there is no national figure. The cards below show what has arrived.` : data ? `Average across ${coverage(data)}. Updated ${timeAgo(measuredAt)}.` : (error ? `${error} Retrying automatically.` : "Loading live readings from CPCB.")}</p>
              </div>
              {loading && !error ? <div className="skeleton round" style={{ width: 132, height: 132 }} /> : !thin && <Gauge aqi={data?.national.aqi} size={132} />}
            </div>
            <div className="stats">
              <Stat label="Most polluted" value={worst ? worst.city : "–"} sub={worst ? `AQI ${worst.aqi}` : ""} color={worst && band(worst.aqi).color} />
              <Stat label="Cleanest" value={best ? best.city : "–"} sub={best ? `AQI ${best.aqi}` : ""} color={best && band(best.aqi).color} />
            </div>
            <div className="dist" role="img" aria-label={`Number of ${pool === measured ? "measured " : ""}cities in each AQI category`}>
              <div className="dist-bar">
                {dist.map((d) => d.n > 0 && <i key={d.label} style={{ flex: d.n, background: d.color }} title={`${d.label}: ${d.n}`} />)}
              </div>
              <ul className="legend">
                {dist.map((d) => (<li key={d.label} style={{ "--c": d.color }}><i />{d.label}<b>{d.n}</b></li>))}
              </ul>
            </div>
          </div>
        </section>

        <section className="workspace" id="map">
          <div className="map-card card" ref={mapRef} {...screen("map")}>
            <ErrorBoundary inline label="The map could not be shown.">
              <Suspense fallback={<div className="skeleton fill" />}>
                {!mapSeen || (loading && !data) ? <div className="skeleton fill" /> : <LiveMap cities={allCities} selected={selKey} onSelect={select} theme={theme} />}
              </Suspense>
            </ErrorBoundary>
          </div>
          <div {...screen("cities")}>{loading && !data ? <div className="card skeleton" style={{ minHeight: 420 }} /> : <Rankings cities={cities} selected={selKey} onSelect={select} />}</div>
        </section>

        <div className="stack live-stack" {...screen("home")}>
          <Watchlist saved={saved} frames={frames} now={dataTime} selected={selKey} onOpen={select} />
          {data && <Movers cities={cities} frames={frames} now={dataTime} onOpen={select} />}
        </div>

        <section className="card alerts-block" id="alerts" aria-label="Alerts" {...screen("alerts")}>
          <h2>Alerts</h2>
          <div className="saved-alert">
            <label>Alert at AQI
              <select value={prefs.threshold} onChange={(e) => prefs.setThreshold(Number(e.target.value))}>
                {[100, 150, 200, 300, 400].map((n) => <option key={n} value={n}>{n}+</option>)}
              </select>
            </label>
            <PushToggle cities={prefs.favs} threshold={prefs.threshold} />
            {perm === "default" && saved.length > 0 && <button className="link-btn" onClick={askPermission}><Bell size={14} aria-hidden /> Enable notifications</button>}
            {perm === "denied" && <span className="muted"><BellOff size={14} aria-hidden /> Notifications blocked</span>}
          </div>
          {!saved.length && <p className="empty-line">Open a city and tap the star to watch it and get alerts.</p>}
          <Alerts saved={saved} onRemove={prefs.toggle} />
          <div className="levels">
            <h3>What each level means</h3>
            <ul>
              {SCALE.map((b, i) => <li key={b.label} style={{ "--c": b.color }}><span>{b.label}</span><b>{i ? SCALE[i - 1].max + 1 : 0} to {b.max}</b></li>)}
            </ul>
          </div>
          {data && (
            <div className="over">
              <h3>{over.length ? `${over.length} ${over.length === 1 ? "city is" : "cities are"} at ${prefs.threshold} or worse now` : `No city is at ${prefs.threshold} or worse right now`}</h3>
              <ul>
                {over.map((c) => (
                  <li key={c.id}><button style={{ "--c": band(c.aqi).color }} onClick={() => select(c)}><span>{c.city}</span><b>{c.aqi}</b></button></li>
                ))}
              </ul>
            </div>
          )}
        </section>

        <div {...screen("cities")}><Compare cities={compared} onRemove={toggleCompare} onClear={() => setCompareIds([])} onOpen={select} /></div>
        <div className="stack" {...screen("ask")}>
          <Ask />
          <Accuracy />
          <Guide />
        </div>
      </main>

      {selected && (
        <ErrorBoundary inline label="Details could not be shown.">
          <CityPanel key={selected.id} city={selected} onClose={close} saved={prefs.favs.includes(selected.id)} onToggleSave={() => prefs.toggle(selected.id)} comparing={compareIds.includes(selected.id)} onToggleCompare={() => toggleCompare(selected.id)} />
        </ErrorBoundary>
      )}

      <Footer ignored={data?.ignored_readings} lastHour={cities.some((c) => c.last_hour != null)} />

      <TabBar view={page ? null : view} onView={showView} saved={saved.length} />
      <Toasts items={toasts} onDismiss={dismissToast} />
      <Search open={searchOpen} onClose={() => setSearchOpen(false)} cities={cities} onPick={select} onFound={(c) => { addExtra(c); select(c); }} />
    </div>
  );
}
