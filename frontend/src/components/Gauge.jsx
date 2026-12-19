import { SCALE, band, ink, useCountUp } from "../lib";

const R = 84;
const SWEEP = 270; // degrees of the dial
const START = 135; // bottom-left

function polar(deg, r = R) {
  const a = (deg * Math.PI) / 180;
  return [100 + r * Math.cos(a), 100 + r * Math.sin(a)];
}

function arc(from, to, r = R) {
  const [x1, y1] = polar(from, r);
  const [x2, y2] = polar(to, r);
  return `M${x1.toFixed(2)} ${y1.toFixed(2)}A${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

export default function Gauge({ aqi, size = 240, label = true }) {
  const shown = useCountUp(aqi);
  const b = band(aqi);
  const pct = aqi == null ? 0 : Math.min(aqi, 500) / 500;
  const end = START + SWEEP * pct;

  let from = 0;
  const segments = SCALE.map((s) => {
    const seg = { ...s, a: START + (SWEEP * from) / 500, z: START + (SWEEP * s.max) / 500 };
    from = s.max;
    return seg;
  });

  return (
    <div className="gauge" style={{ width: size, height: size }} role="img" aria-label={aqi == null ? "No AQI data" : `AQI ${aqi}, ${b.label}`}>
      <svg viewBox="0 0 200 200">
        {segments.map((s) => (
          <path key={s.label} d={arc(s.a + 0.8, s.z - 0.8)} stroke={s.color} strokeOpacity=".22" strokeWidth="10" fill="none" strokeLinecap="round" />
        ))}
        {aqi != null && (
          <path d={arc(START, Math.max(end, START + 0.5))} stroke={b.color} strokeWidth="10" fill="none" strokeLinecap="round" className="gauge-fill" style={{ filter: `drop-shadow(0 0 8px ${b.color}99)` }} />
        )}
        {aqi != null && <circle cx={polar(end)[0]} cy={polar(end)[1]} r="7" fill="#fff" stroke={b.color} strokeWidth="3" />}
      </svg>
      <div className="gauge-center">
        <div className="gauge-value" style={{ color: ink(b.color) }}>{aqi == null ? "–" : shown}</div>
        {label && <div className="gauge-label">{b.label}</div>}
        <div className="gauge-unit">India AQI</div>
      </div>
    </div>
  );
}
