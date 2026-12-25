import { Star } from "lucide-react";
import Live from "./Live";
import { band, ink } from "../lib";
import { trail } from "../live";

function Spark({ values, color }) {
  if (values.length < 2) return <span className="spark-empty">Trend builds hourly</span>;
  const lo = Math.min(...values), span = Math.max(Math.max(...values) - lo, 20);
  const points = values.map((v, i) => `${(i / (values.length - 1)) * 100},${28 - ((v - lo) / span) * 26}`).join(" ");
  return (
    <svg className="spark" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden>
      <polyline points={points} fill="none" stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** The person's starred cities as live tiles. */
export default function Watchlist({ saved, frames, now, selected, onOpen }) {
  return (
    <section className="card watch" aria-label="Your cities">
      <h2>Your cities</h2>
      {!saved.length ? <p className="empty-line"><Star size={15} aria-hidden /> Open a city and tap the star to watch it here.</p> : (
        <div className="watch-grid">
          {saved.map((c) => {
            const values = trail(frames, c, now);
            const delta = values.length > 1 ? values[values.length - 1] - values[values.length - 2] : 0;
            const { color, label } = band(c.aqi);
            return (
              <button key={c.id} className={`saved-chip${selected === c.id ? " on" : ""}`} style={{ "--c": color }} onClick={() => onOpen(c)}>
                <span className="watch-name">{c.city}</span>
                <Live value={c.aqi} className="watch-aqi" style={{ color: ink(color) }} />
                <span className="watch-meta">{label}{delta !== 0 && ` · ${delta > 0 ? "▲" : "▼"} ${Math.abs(delta)}`}</span>
                <Spark values={values} color={color} />
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
