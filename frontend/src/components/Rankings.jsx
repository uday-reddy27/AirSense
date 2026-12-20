import { useMemo, useState } from "react";
import { band, cityKey, ink } from "../lib";

const TABS = [
  ["worst", "Most polluted"],
  ["best", "Cleanest"],
];

export default function Rankings({ cities, selected, onSelect }) {
  const [tab, setTab] = useState("worst");
  const [limit, setLimit] = useState(25);

  const list = useMemo(() => {
    const scored = cities.filter((c) => c.aqi != null);
    return scored.sort((a, b) => (tab === "worst" ? b.aqi - a.aqi : a.aqi - b.aqi));
  }, [cities, tab]);

  return (
    <section className="rank card" aria-label="City rankings">
      <div className="tabs" role="tablist">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => { setTab(k); setLimit(25); }}>{label}</button>
        ))}
      </div>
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
                  <small>{c.state}{c.dominant ? ` · ${c.dominant}` : ""}{c.source === "modelled" ? " · modelled" : ""}</small>
                </span>
                <span className="rank-bar"><i style={{ width: `${Math.min(100, (c.aqi / 500) * 100)}%`, background: b.color }} /></span>
                <span className="rank-aqi" style={{ color: ink(b.color) }}>{c.aqi}</span>
              </button>
            </li>
          );
        })}
      </ol>
      {list.length > limit && <button className="more" onClick={() => setLimit((l) => l + 25)}>Show more ({list.length - limit})</button>}
    </section>
  );
}
