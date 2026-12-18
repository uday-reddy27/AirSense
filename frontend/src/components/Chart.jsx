import { useMemo, useRef, useState } from "react";
import { SCALE, band } from "../lib";

const W = 640;
const H = 220;
const PAD = { l: 34, r: 10, t: 12, b: 24 };

function hourLabel(t) {
  const d = new Date(t);
  return d.toLocaleString("en-IN", { weekday: "short", hour: "numeric", hour12: true });
}

/** Lightweight SVG area chart: history (solid) + forecast (dashed), with a scrub tooltip. */
export default function Chart({ series }) {
  const ref = useRef(null);
  const [hover, setHover] = useState(null);

  const model = useMemo(() => {
    const pts = (series || []).map((p, i) => ({ ...p, i })).filter((p) => p.aqi != null);
    if (pts.length < 2) return null;
    const maxV = Math.max(100, ...pts.map((p) => p.aqi));
    const top = Math.ceil((maxV * 1.12) / 50) * 50;
    const x = (i) => PAD.l + (i / (series.length - 1)) * (W - PAD.l - PAD.r);
    const y = (v) => PAD.t + (1 - v / top) * (H - PAD.t - PAD.b);
    const nowIdx = (() => {
      const now = Date.now();
      let k = 0;
      series.forEach((p, i) => { if (new Date(p.t).getTime() <= now) k = i; });
      return k;
    })();
    const line = (arr) => arr.map((p, k) => `${k ? "L" : "M"}${x(p.i).toFixed(1)} ${y(p.aqi).toFixed(1)}`).join("");
    const past = pts.filter((p) => p.i <= nowIdx);
    const future = pts.filter((p) => p.i >= nowIdx);
    const base = H - PAD.b;
    const area = past.length > 1 ? `${line(past)}L${x(past[past.length - 1].i)} ${base}L${x(past[0].i)} ${base}Z` : "";
    const ticks = SCALE.filter((s) => s.max <= top).map((s) => s.max);
    return { pts, top, x, y, nowIdx, past, future, line, area, ticks };
  }, [series]);

  if (!model) return <div className="chart-empty">Forecast data isn't available for this city right now.</div>;
  const { pts, x, y, nowIdx, past, future, line, area, ticks } = model;
  const nowColor = band(series[nowIdx]?.aqi).color;

  function onMove(e) {
    const box = ref.current.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * W;
    const idx = Math.round(((px - PAD.l) / (W - PAD.l - PAD.r)) * (series.length - 1));
    const p = series[Math.max(0, Math.min(series.length - 1, idx))];
    setHover(p && p.aqi != null ? { ...p, idx: Math.max(0, Math.min(series.length - 1, idx)) } : null);
  }

  const hb = hover ? band(hover.aqi) : null;
  return (
    <div className="chart" onPointerLeave={() => setHover(null)}>
      <svg ref={ref} viewBox={`0 0 ${W} ${H}`} onPointerMove={onMove} onPointerDown={onMove} role="img" aria-label="AQI over the last 48 hours and next 48 hours">
        <defs>
          <linearGradient id="fillg" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor={nowColor} stopOpacity=".38" />
            <stop offset="1" stopColor={nowColor} stopOpacity="0" />
          </linearGradient>
        </defs>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} className="grid" />
            <text x={PAD.l - 6} y={y(t) + 3} textAnchor="end" className="axis">{t}</text>
          </g>
        ))}
        {area && <path d={area} fill="url(#fillg)" />}
        <path d={line(past)} fill="none" stroke={nowColor} strokeWidth="2.4" strokeLinejoin="round" strokeLinecap="round" />
        <path d={line(future)} fill="none" stroke={nowColor} strokeWidth="2.4" strokeDasharray="5 5" strokeLinecap="round" opacity=".85" />
        <line x1={x(nowIdx)} x2={x(nowIdx)} y1={PAD.t} y2={H - PAD.b} className="now" />
        <text x={x(nowIdx) + 6} y={PAD.t + 10} className="axis now-label">Now</text>
        <text x={PAD.l} y={H - 6} className="axis">{hourLabel(series[0].t)}</text>
        <text x={W - PAD.r} y={H - 6} textAnchor="end" className="axis">{hourLabel(series[series.length - 1].t)}</text>
        {hover && (
          <g>
            <line x1={x(hover.idx)} x2={x(hover.idx)} y1={PAD.t} y2={H - PAD.b} className="scrub" />
            <circle cx={x(hover.idx)} cy={y(hover.aqi)} r="5" fill={hb.color} stroke="#fff" strokeWidth="2" />
          </g>
        )}
      </svg>
      <div className="chart-readout" aria-live="polite">
        {hover ? (
          <>
            <span className="dot" style={{ background: hb.color }} />
            <strong>{hover.aqi}</strong> {hb.label}
            <span className="muted"> · {hourLabel(hover.t)}{hover.idx > nowIdx ? " (forecast)" : ""}</span>
          </>
        ) : (
          <span className="muted">Hover or drag across the chart · dashed line is forecast</span>
        )}
      </div>
    </div>
  );
}
