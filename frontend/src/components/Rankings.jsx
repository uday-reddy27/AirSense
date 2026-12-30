import { useMemo, useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import { SCALE, band, cityKey } from "../lib";
import Live from "./Live";

const TABS = [["worst", "Most polluted"], ["best", "Cleanest"]];
const PAGE = 25;

export default function Rankings({ cities, selected, onSelect }) {
  const [tab, setTab] = useState("worst");
  const [limit, setLimit] = useState(PAGE);
  const [state, setState] = useState("");
  const [cat, setCat] = useState(null); // index into SCALE or null
  const [text, setText] = useState("");

  const states = useMemo(() => [...new Set(cities.map((c) => c.state))].sort(), [cities]);

  const list = useMemo(() => {
    const t = text.trim().toLowerCase();
    const lo = cat == null ? -1 : cat === 0 ? -1 : SCALE[cat - 1].max;
    return cities
      .filter((c) => c.aqi != null && (!state || c.state === state) && (cat == null || (c.aqi > lo && c.aqi <= SCALE[cat].max)) && (!t || c.city.toLowerCase().includes(t)))
      .sort((a, b) => (tab === "worst" ? b.aqi - a.aqi : a.aqi - b.aqi));
  }, [cities, tab, state, cat, text]);

  const reset = () => { setLimit(PAGE); };
  const filtered = state || cat != null || text;

  return (
    <section className="rank card" aria-label="City rankings">
      <div className="tabs" role="tablist">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); reset(); }}>{label}</button>
        ))}
      </div>

      <div className="filters">
        <div className="chips" role="group" aria-label="Filter by category">
          {SCALE.map((s, i) => (
            <button key={s.label} className={`fchip${cat === i ? " on" : ""}`} aria-pressed={cat === i} title={s.label} onClick={() => { setCat(cat === i ? null : i); reset(); }}>
              <i style={{ background: s.color }} />
            </button>
          ))}
        </div>
        <select aria-label="Filter by state" value={state} onChange={(e) => { setState(e.target.value); reset(); }}>
          <option value="">All states</option>
          {states.map((s) => <option key={s}>{s}</option>)}
        </select>
        <input type="search" placeholder="Filter city" aria-label="Filter cities by name" value={text} onChange={(e) => { setText(e.target.value); reset(); }} />
      </div>
      <p className="count" aria-live="polite"><SlidersHorizontal size={12} aria-hidden /> {list.length} {list.length === 1 ? "city" : "cities"}{filtered && <button className="link-btn" onClick={() => { setState(""); setCat(null); setText(""); reset(); }}>Reset</button>}</p>

      <ol className="rank-list">
        {list.slice(0, limit).map((c, i) => {
          const b = band(c.aqi);
          const sel = cityKey(c) === selected;
          return (
            <li key={c.id}>
              <button className={`rank-row${sel ? " on" : ""}`} onClick={() => onSelect(c)} aria-current={sel}>
                <span className="rank-n">{i + 1}</span>
                <span className="grow">
                  <strong>{c.city}</strong>
                  <small>{c.state}{c.dominant ? ` · ${c.dominant}` : ""}{c.source === "modelled" ? " · modelled" : c.source === "openaq" ? " · OpenAQ" : ""}</small>
                </span>
                <span className="rank-bar"><i style={{ width: `${Math.min(100, (c.aqi / 500) * 100)}%`, background: b.color }} /></span>
                <Live value={c.aqi} className="rank-aqi" style={{ background: b.color, color: b.on }} />
              </button>
            </li>
          );
        })}
        {!list.length && <li className="empty">No cities match these filters.</li>}
      </ol>
      {list.length > limit && <button className="more" onClick={() => setLimit((l) => l + PAGE)}>Show more ({list.length - limit})</button>}
    </section>
  );
}
