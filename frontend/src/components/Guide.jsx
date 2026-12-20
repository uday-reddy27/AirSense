import { SCALE } from "../lib";

const MEANING = [
  ["0–50", "Minimal impact"],
  ["51–100", "Minor breathing discomfort to sensitive people"],
  ["101–200", "Breathing discomfort to people with lung or heart disease, children and older adults"],
  ["201–300", "Breathing discomfort to most people on prolonged exposure"],
  ["301–400", "Respiratory illness on prolonged exposure"],
  ["401–500", "Affects healthy people and seriously impacts those with existing disease"],
];

export default function Guide() {
  return (
    <details className="guide card">
      <summary>How to read the AQI colours</summary>
      <ul>
        {SCALE.map((s, i) => (
          <li key={s.label}>
            <i style={{ background: s.color }} />
            <strong>{s.label}</strong>
            <span className="range">{MEANING[i][0]}</span>
            <span className="muted">{MEANING[i][1]}</span>
          </li>
        ))}
      </ul>
      <p className="fineprint">Scale: India National AQI (CPCB). Dashed pins and "modelled" labels are model estimates, not station readings.</p>
    </details>
  );
}
