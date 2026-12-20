import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { band } from "../lib";

/** Past-week sparkline from stored hourly snapshots, plus last 24 h vs the same day last week. */
export default function Trend({ data }) {
  const pts = data?.series || [];
  if (pts.length < 3) return <p className="muted">History builds up hour by hour. Check back soon.</p>;
  const W = 600, H = 90, max = Math.max(100, ...pts.map((p) => p.aqi));
  const t0 = new Date(pts[0].t).getTime(), span = Math.max(1, new Date(pts[pts.length - 1].t).getTime() - t0);
  const xy = (p) => `${((new Date(p.t).getTime() - t0) / span * W).toFixed(1)},${(H - 6 - (p.aqi / max) * (H - 12)).toFixed(1)}`;
  const line = pts.map(xy).join(" ");
  const last = pts[pts.length - 1];
  const { last_24h: cur, week_ago_24h: prev, change } = data.summary;
  const Icon = change == null || Math.abs(change) < 10 ? Minus : change > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <div className="trend">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label="AQI over the stored history">
        <polyline points={line} fill="none" stroke={band(last.aqi).color} strokeWidth="2.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      </svg>
      <p className="fineprint">{Math.round(span / 3600000)} h of stored readings · peak {Math.max(...pts.map((p) => p.aqi))}, low {Math.min(...pts.map((p) => p.aqi))}</p>
      {change != null && (
        <div className="outlook"><Icon size={18} aria-hidden /><span>Last 24 h avg <strong>{cur}</strong> vs <strong>{prev}</strong> same time last week ({change > 0 ? "+" : ""}{change})</span></div>
      )}
    </div>
  );
}
