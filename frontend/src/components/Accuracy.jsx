import { useState } from "react";
import { api } from "../lib";

const cell = (v) => (v == null ? "–" : `±${v}`);

/** Measured forecast error, loaded only when the section is opened. */
export default function Accuracy() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = () => {
    setError("");
    api.accuracy().then(setData).catch((err) => setError(err.message));
  };
  return (
    <details className="card accuracy" onToggle={(e) => { if (e.currentTarget.open) load(); }}>
      <summary>How accurate is the forecast?</summary>
      {error && <p className="muted">{error} <button className="link-btn" onClick={load}>Try again</button></p>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && (
        <>
          <table>
            <thead><tr><th>Hours ahead</th><th>Our forecast</th><th>“Same as now”</th><th>Checked</th></tr></thead>
            <tbody>
              {data.leads.map((r) => (
                <tr key={r.lead}><td>{r.lead}</td><td>{cell(r.adjusted)}</td><td>{cell(r.same_as_now)}</td><td>{r.samples}</td></tr>
              ))}
            </tbody>
          </table>
          {data.warnings && <p>Early warnings checked: <strong>{data.warnings.checked}</strong>, came true: <strong>{data.warnings.came_true}</strong>.</p>}
          <p className="fineprint">Forecasts of the station’s 24-hour figure in major cities: average miss in AQI points, smaller is better. The hour-by-hour chart is a model estimate and is not scored here. A figure appears after {data.min_samples} checks.</p>
        </>
      )}
    </details>
  );
}
