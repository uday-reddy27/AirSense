import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { ArrowDown, ArrowUp, LocateFixed, Minus } from "lucide-react";
import SafeAlert from "./SafeAlert";
import LanguagePicker from "./LanguagePicker";
import { bandAdvice, bandName, personalAdvice, useLang } from "../i18n";
import { SCALE, api, band, timeAgo } from "../lib";
import { nearestStation, nextHours, sinceYesterday, MAX_STATION_KM } from "../home";

const StationFigure = lazy(() => import("./StationFigure"));

const stored = () => { try { return JSON.parse(localStorage.getItem("airsense-home")); } catch { return null; } };
const profile = () => { try { return localStorage.getItem("airsense-profile") || "general"; } catch { return "general"; } };
const hour = (t) => new Date(t).toLocaleTimeString("en-IN", { hour: "numeric" });

/** 24 bars, one per forecast hour: height and colour show AQI, the cleanest is marked. */
function HourStrip({ hours }) {
  const top = Math.max(100, ...hours.map((h) => h.aqi));
  const best = hours.reduce((a, b) => (b.aqi < a.aqi ? b : a));
  return (
    <figure className="strip">
      <figcaption>Next 24 hours, hour-by-hour model estimate. Cleanest around <strong>{hour(best.t)}</strong> (AQI {best.aqi}).</figcaption>
      <div className="strip-bars" role="img" aria-label={`Forecast for the next ${hours.length} hours, lowest AQI ${best.aqi} around ${hour(best.t)}`}>
        {hours.map((h) => <i key={h.t} className={h === best ? "best" : ""} style={{ height: `${Math.max(8, (h.aqi / top) * 100)}%`, background: band(h.aqi).color }} title={`${hour(h.t)}: AQI ${h.aqi}`} />)}
      </div>
      <div className="strip-axis"><span>{hour(hours[0].t)}</span><span>{hour(hours[Math.floor(hours.length / 2)].t)}</span><span>{hour(hours[hours.length - 1].t)}</span></div>
    </figure>
  );
}

export default function Home({ cities, fallbackId, onOpen }) {
  const [place, setPlace] = useState(stored); // { id, lat, lon }
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [extra, setExtra] = useState({});
  const [lang, setLang] = useLang();

  const locate = useCallback(() => {
    if (!("geolocation" in navigator)) { setError("This browser can't share a location."); return; }
    setBusy(true); setError("");
    navigator.geolocation.getCurrentPosition(async ({ coords }) => {
      try {
        const { city } = await api.nearest(coords.latitude, coords.longitude);
        const next = { id: city.id, lat: coords.latitude, lon: coords.longitude };
        setPlace(next);
        try { localStorage.setItem("airsense-home", JSON.stringify(next)); } catch { /* private mode */ }
      } catch (e) { setError(e.status === 404 ? "No monitored city near you yet. Search for your town instead." : e.message); }
      setBusy(false);
    }, () => { setBusy(false); setError("Location is off. Allow it in your browser, or save a city to see it here."); }, { timeout: 10000, maximumAge: 300000 });
  }, []);

  // Refresh the position silently only if the person already allowed it.
  useEffect(() => { navigator.permissions?.query({ name: "geolocation" }).then((p) => p.state === "granted" && locate()).catch(() => {}); }, [locate]);

  const city = cities.find((c) => c.id === (place?.id || fallbackId));

  useEffect(() => {
    if (!city) return;
    const ctl = new AbortController();
    const put = (patch) => !ctl.signal.aborted && setExtra((x) => ({ ...(x.id === city.id ? x : {}), id: city.id, ...patch }));
    api.insights(city, profile(), ctl.signal).then((insights) => put({ insights })).catch(() => {});
    api.forecast(city, ctl.signal).then((forecast) => put({ forecast })).catch(() => put({ noForecast: true }));
    api.history(city, ctl.signal).then((history) => put({ history })).catch(() => {});
    api.city(city, ctl.signal).then((detail) => put({ detail })).catch(() => {});
    return () => ctl.abort();
  }, [city?.id, city?.aqi]);

  if (!city) {
    return (
      <section className="card home home-empty" aria-label="Your air">
        <Suspense fallback={<div className="figure" />}><StationFigure /></Suspense>
        <h1>What’s the air like where you are?</h1>
        <p className="muted">See your nearest station, the cleanest hour today and how it compares with yesterday.</p>
        <button className="btn" onClick={locate} disabled={busy}><LocateFixed size={18} aria-hidden /> {busy ? "Finding you…" : "Use my location"}</button>
        {error && <p className="fineprint" role="status">{error}</p>}
      </section>
    );
  }

  const data = extra.id === city.id ? extra : {};
  const b = band(city.aqi);
  const here = place?.id === city.id ? place : null;
  const station = nearestStation(data.detail?.stations, here);
  const estimate = city.source === "modelled";
  const change = estimate ? null : sinceYesterday(data.history?.series, city.aqi);
  const hours = nextHours(data.forecast?.series);
  const Trend = !change ? Minus : change > 0 ? ArrowUp : ArrowDown;

  return (
    <section className="card home" style={{ "--accent": b.color }} aria-label="Your air">
      <div className="home-head">
        <div>
          <h1>{city.city}</h1>
          <p className="muted">{here ? "Your location" : "Saved city"}{estimate ? ", modelled estimate" : ""}, updated {timeAgo(city.updated)}</p>
        </div>
        <button className="btn ghost" onClick={locate} disabled={busy}><LocateFixed size={16} aria-hidden /> {busy ? "Finding…" : "Locate me"}</button>
      </div>

      <div className="home-now">
        <strong className="home-aqi">{city.aqi ?? "–"}</strong>
        <div>
          <p className="home-band" style={{ "--c": b.color }}>{bandName(b.label, lang)}</p>
          {city.last_hour != null && <p className="last-hour">24-hour AQI above. Last hour: <b>{city.last_hour}</b> ({bandName(band(city.last_hour).label, lang)})</p>}
          <p lang={lang}>{data.insights ? personalAdvice(data.insights.advice.text, lang) : bandAdvice(b.label, city.advice, lang)}</p>
        </div>
      </div>
      {city.aqi != null && (
        <div className="scale" style={{ "--pos": `${Math.min(500, city.aqi) / 5}%` }} role="img" aria-label={`AQI ${city.aqi} on a scale of 0 to 500`}>
          {SCALE.map((s) => <i key={s.label} style={{ background: s.color }} />)}
          <b />
        </div>
      )}
      <dl className="facts">
        <div><dt>Nearest station</dt><dd>
          {station ? <>{station.name.split(",")[0]} <b>{station.aqi}</b><small>{station.distance.toFixed(1)} km away{station.last_hour != null ? `, last hour ${station.last_hour}` : ""}, updated {timeAgo(station.updated)}</small></>
            : estimate ? <>No station reading<small>the figure above is a model estimate</small></>
            : here && data.detail ? <>None within {MAX_STATION_KM} km<small>showing the city average</small></>
            : <>City average<small>{city.station_count} station{city.station_count === 1 ? "" : "s"}</small></>}
        </dd></div>
        <div><dt>Since yesterday</dt><dd>{estimate ? <>Not compared<small>estimates only</small></> : change == null ? <>Not known yet<small>needs a day of history</small></> : <><Trend size={15} aria-hidden /> {change === 0 ? "No change" : `${Math.abs(change)} ${change > 0 ? "worse" : "better"}`}</>}</dd></div>
      </dl>

      {hours.length > 3 ? <HourStrip hours={hours} /> : <p className="muted">{data.noForecast ? "The forecast is unavailable right now." : "Loading the forecast…"}</p>}

      <div className="home-actions">
        <button className="btn" onClick={() => onOpen(city)}>See full details</button>
        <SafeAlert city={city} />
      </div>
      <LanguagePicker lang={lang} onChange={setLang} />
      {error && <p className="fineprint" role="status">{error}</p>}
    </section>
  );
}
