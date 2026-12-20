import { X, GitCompareArrows } from "lucide-react";
import { band, ink } from "../lib";

const ROWS = [["PM2.5", 250], ["PM10", 430], ["NO₂", 400], ["SO₂", 380], ["CO", 34], ["O₃", 748]];

/** Side-by-side comparison of up to three cities, from data already in the snapshot. */
export default function Compare({ cities, onRemove, onClear, onOpen }) {
  if (!cities.length) return null;
  return (
    <section className="card compare" aria-label="City comparison">
      <header className="compare-head">
        <h2><GitCompareArrows size={18} aria-hidden /> Compare cities</h2>
        <span className="muted">{cities.length < 2 ? "Add one more city from its panel to compare." : "Current readings, same scale."}</span>
        <button className="link-btn" onClick={onClear}>Clear</button>
      </header>
      <div className="compare-grid" style={{ "--n": cities.length }}>
        <div className="cmp-label" />
        {cities.map((c) => {
          const b = band(c.aqi);
          return (
            <div className="cmp-col head" key={c.id}>
              <button className="cmp-name" onClick={() => onOpen(c)}>{c.city}<small>{c.state}</small></button>
              <strong className="cmp-aqi" style={{ color: ink(b.color) }}>{c.aqi ?? "–"}</strong>
              <span className="chip" style={{ background: `${b.color}22`, color: ink(b.color) }}>{b.label}</span>
              <button className="icon-btn sm" onClick={() => onRemove(c.id)} aria-label={`Remove ${c.city} from comparison`}><X size={14} /></button>
            </div>
          );
        })}
        {ROWS.map(([name, max]) => (
          <div className="cmp-row" key={name} role="row">
            <div className="cmp-label">{name}</div>
            {cities.map((c) => {
              const v = c.pollutants?.[name];
              const best = Math.min(...cities.map((x) => x.pollutants?.[name] ?? Infinity));
              return (
                <div className="cmp-col" key={c.id}>
                  {v == null ? <span className="muted">–</span> : (
                    <>
                      <span className="cmp-bar"><i style={{ width: `${Math.min(100, (v / max) * 100)}%` }} /></span>
                      <span className={`cmp-val${cities.length > 1 && v === best ? " best" : ""}`}>{v}</span>
                    </>
                  )}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </section>
  );
}
