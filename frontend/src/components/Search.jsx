import { useEffect, useMemo, useRef, useState } from "react";
import { Search as SearchIcon, CornerDownLeft } from "lucide-react";
import { api, band } from "../lib";

/** Cmd/Ctrl+K command palette over all cities. */
export default function Search(props) {
  // Mounting only while open gives every opening a fresh query and focus.
  return props.open ? <Palette {...props} /> : null;
}

function Palette({ onClose, cities, onPick, onFound }) {
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const input = useRef(null);

  const results = useMemo(() => {
    const s = q.trim().toLowerCase();
    const pool = cities.filter((c) => c.aqi != null);
    if (!s) return pool.slice(0, 8);
    return pool
      .map((c) => {
        const name = c.city.toLowerCase();
        const score = name === s ? 0 : name.startsWith(s) ? 1 : name.includes(s) ? 2 : c.state.toLowerCase().includes(s) ? 3 : 9;
        return { c, score };
      })
      .filter((x) => x.score < 9)
      .sort((a, b) => a.score - b.score || b.c.aqi - a.c.aqi)
      .slice(0, 10)
      .map((x) => x.c);
  }, [q, cities]);

  const [lookup, setLookup] = useState({ busy: false, error: "" });
  useEffect(() => { setActive(0); setLookup({ busy: false, error: "" }); }, [q]);
  const canLookup = results.length === 0 && q.trim().length >= 3;

  async function findPlace() {
    if (lookup.busy) return;
    setLookup({ busy: true, error: "" });
    try {
      onFound(await api.lookup(q.trim()));
      onClose();
    } catch (e) {
      setLookup({ busy: false, error: e.message });
    }
  }

  function onKey(e) {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(results.length - 1, a + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(0, a - 1)); }
    else if (e.key === "Enter" && results[active]) { onPick(results[active]); onClose(); }
    else if (e.key === "Enter" && canLookup) findPlace();
    else if (e.key === "Escape") onClose();
  }

  return (
    <div className="overlay" onMouseDown={onClose}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Search cities" onMouseDown={(e) => e.stopPropagation()}>
        <div className="palette-input">
          <SearchIcon size={18} aria-hidden />
          <input ref={input} autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder="Search a city or state…" aria-label="Search" role="combobox" aria-expanded="true" aria-controls="search-results" />
          <kbd>esc</kbd>
        </div>
        <ul id="search-results" role="listbox">
          {results.length === 0 && (
            <li className="palette-empty">
              No monitored city matches “{q}”.
              {canLookup && <button className="link-btn" onClick={findPlace} disabled={lookup.busy}>{lookup.busy ? "Looking up…" : "Get an estimate for this town"}</button>}
              {lookup.error && <span role="alert"> {lookup.error}</span>}
            </li>
          )}
          {results.map((c, i) => {
            const b = band(c.aqi);
            return (
              <li key={c.id} role="option" aria-selected={i === active} className={i === active ? "on" : ""} onMouseEnter={() => setActive(i)} onClick={() => { onPick(c); onClose(); }}>
                <span className="st-aqi" style={{ background: b.color, color: c.aqi <= 200 ? "#0a0e1a" : "#fff" }}>{c.aqi}</span>
                <span className="grow"><strong>{c.city}</strong><small>{c.state}</small></span>
                <span className="muted">{b.label}</span>
                {i === active && <CornerDownLeft size={14} aria-hidden />}
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
