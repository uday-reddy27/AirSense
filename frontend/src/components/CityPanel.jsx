import { useEffect, useRef, useState } from "react";
import { X, TrendingUp, TrendingDown, Minus, MapPin, Star, Share2, GitCompareArrows } from "lucide-react";
import Gauge from "./Gauge";
import Chart from "./Chart";
import Trend from "./Trend";
import SafeAlert from "./SafeAlert";
import LanguagePicker from "./LanguagePicker";
import { personalAdvice, useLang } from "../i18n";
import { api, band, ink, shareCity, timeAgo } from "../lib";

const LIMITS = { "PM2.5": 60, PM10: 100, "NO₂": 80, "SO₂": 80, CO: 2, "O₃": 100, "NH₃": 400 };
const UNITS = { CO: "mg/m³" };

function Pollutants({ values }) {
  const rows = Object.entries(values || {});
  if (!rows.length) return <p className="muted">No pollutant readings.</p>;
  return (
    <div className="poll">
      {rows.map(([name, v]) => {
        const ratio = v / (LIMITS[name] || 100);
        return (
          <div className="poll-row" key={name}>
            <span className="poll-name">{name}</span>
            <div className="poll-bar" title={`${Math.round(ratio * 100)}% of the CPCB 'satisfactory' limit`}>
              <i style={{ transform: `scaleX(${Math.min(1, ratio * 0.6)})`, background: ratio <= 1 ? "var(--good)" : ratio <= 2 ? "var(--mod)" : "var(--bad)" }} />
            </div>
            <span className="poll-val">{v}<small> {UNITS[name] || "µg/m³"}</small></span>
          </div>
        );
      })}
    </div>
  );
}

function Outlook({ data }) {
  if (!data?.series) return null;
  const now = Date.now();
  const future = data.series.filter((p) => new Date(p.t).getTime() > now && p.aqi != null);
  const cur = [...data.series].reverse().find((p) => new Date(p.t).getTime() <= now && p.aqi != null);
  if (!future.length || !cur) return null;
  const next24 = future.slice(0, 24);
  const avg = Math.round(next24.reduce((s, p) => s + p.aqi, 0) / next24.length);
  const diff = avg - cur.aqi;
  const Icon = Math.abs(diff) < 10 ? Minus : diff > 0 ? TrendingUp : TrendingDown;
  const text = Math.abs(diff) < 10 ? "about the same" : diff > 0 ? "getting worse" : "improving";
  return (
    <div className="outlook">
      <Icon size={18} aria-hidden />
      <span>Next 24 h: <strong>{text}</strong> · avg AQI {avg} ({band(avg).label})</span>
    </div>
  );
}

const PROFILES = [["general", "Healthy adult"], ["asthma", "Asthma"], ["child", "Child"], ["elderly", "Older adult"], ["runner", "Runner"]];
const hourLabel = (t) => new Date(t).toLocaleString("en-IN", { weekday: "short", hour: "numeric" });
const readProfile = () => { try { return localStorage.getItem("airsense-profile") || "general"; } catch { return "general"; } };

function Insights({ city }) {
  const [profile, setProfile] = useState(readProfile);
  const [data, setData] = useState(null);
  const [lang, setLang] = useLang();
  useEffect(() => {
    const ctl = new AbortController();
    try { localStorage.setItem("airsense-profile", profile); } catch { /* private mode */ }
    api.insights(city, profile, ctl.signal).then(setData).catch((e) => e.name !== "AbortError" && setData({ failed: true }));
    return () => ctl.abort();
  }, [city.id, city.aqi, profile]);

  if (data?.failed) return <section><p className="advice">{city.advice}</p><p className="muted">Personal insights are unavailable right now.</p></section>;
  const { change_1h: change, confidence, advice, best_hours: best, model } = data || {};
  return (
    <section>
      <h3>For you</h3>
      <label className="inline-field">Who is going out?
        <select value={profile} onChange={(e) => setProfile(e.target.value)}>
          {PROFILES.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
        </select>
      </label>
      <LanguagePicker lang={lang} onChange={setLang} />
      {!data ? <div className="skeleton" style={{ height: 90 }} /> : (
        <>
          <p lang={lang}><strong>{personalAdvice(advice.text, lang)}</strong></p>
          {change != null && change !== 0 && <p className="muted">{change > 0 ? "▲" : "▼"} {Math.abs(change)} since the last stored hour</p>}
          {best?.length > 0 && <p className="muted">Cleanest hours ahead (forecast): {best.map((h) => `${hourLabel(h.t)} (${h.aqi})`).join(", ")}</p>}
          <p className={`badge ${confidence.level}`}>Data confidence: {confidence.level}</p>
          {confidence.reasons.map((r) => <p className="fineprint" key={r}>{r}</p>)}
          {model && (
            <p className="muted">Experimental model, same hour tomorrow: <strong>AQI {model.aqi}</strong>
              <span className="fineprint"> Test error ±{model.mae} vs ±{model.baseline_mae} for “same as now”{model.beats_baseline ? "" : ", so it is not better than that guess here"}. Trained on {model.basis}.</span>
            </p>
          )}
        </>
      )}
    </section>
  );
}

export default function CityPanel({ city, onClose, saved, onToggleSave, comparing, onToggleCompare }) {
  const [detail, setDetail] = useState(null);
  const [hist, setHist] = useState(null);
  const [shareMsg, setShareMsg] = useState("");
  const [fc, setFc] = useState({ loading: true });
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const ctl = new AbortController();
    setDetail(null);
    setHist(null);
    api.history(city, ctl.signal).then(setHist).catch(() => setHist({ series: [], summary: {} }));
    setFc({ loading: true });
    api.city(city, ctl.signal).then(setDetail).catch(() => {});
    api.forecast(city, ctl.signal).then((d) => setFc({ data: d })).catch((e) => e.name !== "AbortError" && setFc({ error: e.message }));
    return () => ctl.abort();
  }, [city.id, city.aqi, retry]);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Phones: drag the sheet's header down to close it.
  const sheet = useRef(null);
  const drag = useRef(null);
  const onTouchStart = (e) => { drag.current = window.innerWidth <= 720 && sheet.current.scrollTop <= 0 ? { from: e.touches[0].clientY, by: 0 } : null; };
  const onTouchMove = (e) => {
    if (!drag.current) return;
    drag.current.by = Math.max(0, e.touches[0].clientY - drag.current.from);
    sheet.current.style.transform = `translateY(${drag.current.by}px)`;
  };
  const onTouchEnd = () => {
    if (drag.current?.by > 90) onClose();
    else sheet.current.style.transform = "";
    drag.current = null;
  };

  const b = band(city.aqi);
  const stations = detail?.stations || [];

  return (
    <aside ref={sheet} className="panel" style={{ "--accent": b.color }} aria-label={`Air quality details for ${city.city}`}>
      <header className="panel-head" onTouchStart={onTouchStart} onTouchMove={onTouchMove} onTouchEnd={onTouchEnd} onTouchCancel={onTouchEnd}>
        <div>
          <h2>{city.city}</h2>
          <p className="muted"><MapPin size={13} aria-hidden /> {city.state} · {city.station_count} station{city.station_count === 1 ? "" : "s"} · {timeAgo(city.updated)}</p>
        </div>
        <div className="head-actions">
          <button className={`icon-btn${comparing ? " on" : ""}`} onClick={onToggleCompare} aria-pressed={comparing} aria-label={comparing ? "Remove from comparison" : "Add to comparison"} title="Compare"><GitCompareArrows size={18} /></button>
          <button className={`icon-btn${saved ? " on" : ""}`} onClick={onToggleSave} aria-pressed={saved} aria-label={saved ? "Remove from saved cities" : "Save city"} title={saved ? "Saved" : "Save city"}><Star size={18} fill={saved ? "currentColor" : "none"} /></button>
          <button className="icon-btn" onClick={async () => { const r = await shareCity(city); setShareMsg(r === "copied" ? "Link copied" : r === "downloaded" ? "Card downloaded" : ""); setTimeout(() => setShareMsg(""), 2500); }} aria-label="Share city card" title="Share"><Share2 size={18} /></button>
          <button className="icon-btn" onClick={onClose} aria-label="Close details"><X size={18} /></button>
        </div>
      </header>

      {city.source === "openaq" && <p className="est-note solid">Measured by a monitoring station reported through OpenAQ (not in the CPCB feed today).</p>}
      {city.source === "modelled" && <p className="est-note">Modelled estimate from the Open-Meteo CAMS model, not a station measurement.</p>}

      <div className="panel-hero">
        <Gauge aqi={city.aqi} size={190} />
        <div className="panel-hero-side">
          {city.last_hour != null && <p className="muted">Last hour<br /><strong>{city.last_hour} ({band(city.last_hour).label})</strong><br /><span className="fineprint">The dial shows the 24-hour AQI.</span></p>}
          {city.dominant && <p className="muted">Main pollutant<br /><strong>{city.dominant}</strong></p>}
        </div>
      </div>
      <SafeAlert city={city} />

      <Insights city={city} />

      <section>
        <h3>Next 48 hours</h3>
        {fc.loading && <div className="skeleton" style={{ height: 220 }} />}
        {fc.error && <p className="muted">{fc.error}. <button className="link-btn" onClick={() => setRetry((n) => n + 1)}>Try again</button></p>}
        {fc.data && (<><Outlook data={fc.data} /><Chart series={fc.data.series} /><p className="fineprint">{fc.data.model}</p></>)}
      </section>

      {shareMsg && <p className="fineprint" role="status">{shareMsg}</p>}

      <section>
        <h3>Past week <span className="muted">· stored hourly</span></h3>
        {!hist ? <div className="skeleton" style={{ height: 90 }} /> : <Trend data={hist} />}
      </section>

      <section>
        <h3>Pollutants <span className="muted">· city average</span></h3>
        <Pollutants values={city.pollutants} />
      </section>

      <section>
        <h3>Monitoring stations</h3>
        {!detail && <div className="skeleton" style={{ height: 120 }} />}
        <ul className="stations">
          {stations.map((s) => {
            const sb = band(s.aqi);
            return (
              <li key={s.name}>
                <span className="st-aqi" style={{ background: sb.color, color: s.aqi != null && s.aqi <= 200 ? "#0a0e1a" : "#fff" }}>{s.aqi ?? "–"}</span>
                <span className="st-name">{s.name.replace(/,\s*[^,]+\s-\s*[^,-]+$/, "")}<small>{s.dominant ? `${s.dominant} · ` : s.aqi == null ? "Not enough data for AQI · " : ""}{s.last_hour != null ? `last hour ${s.last_hour} · ` : ""}{timeAgo(s.updated)}</small></span>
              </li>
            );
          })}
        </ul>
      </section>
    </aside>
  );
}
