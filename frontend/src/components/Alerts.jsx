import { useCallback, useEffect, useState } from "react";
import { api, currentEndpoint } from "../lib";

const HOURS = Array.from({ length: 24 }, (_, h) => h);
const clock = (h) => `${h % 12 || 12} ${h < 12 ? "am" : "pm"}`;

/** Everything this device is signed up for, with a way to remove it. */
export default function Alerts({ saved, onRemove }) {
  const [push, setPush] = useState(false);
  const [open, setOpen] = useState(false);
  const [endpoint, setEndpoint] = useState(null);
  const [status, setStatus] = useState(null);
  const [msg, setMsg] = useState("");

  useEffect(() => { api.features().then((f) => setPush(!!f.push)).catch(() => {}); }, []);

  const load = useCallback(async () => {
    try {
      const found = await currentEndpoint();
      setEndpoint(found);
      setStatus(found ? await api.pushStatus(found) : null);
      setMsg("");
    } catch (e) { setMsg(e.message); }
  }, []);
  useEffect(() => { if (open) load(); }, [open, load]);

  if (!push) return null;

  const act = async (work, done) => {
    try { await work(); await load(); setMsg(done); } catch (e) { setMsg(e.message); }
  };
  const quiet = status?.quiet;
  const setQuiet = (start, end) => act(() => api.setQuiet(endpoint, start, end), start === null ? "Quiet hours are off." : `No alerts from ${clock(start)} to ${clock(end)}.`);

  return (
    <details className="card manage" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Manage alerts</summary>

      <h3>Saved cities</h3>
      {saved.length ? (
        <ul>
          {saved.map((c) => (
            <li key={c.id}><span>{c.city}</span><button className="link-btn" onClick={() => onRemove(c.id)} aria-label={`Remove ${c.city}`}>Remove</button></li>
          ))}
        </ul>
      ) : <p className="muted">None yet. Open a city and tap the star.</p>}

      <h3>Waiting to clear</h3>
      {status?.safe.length ? (
        <ul>
          {status.safe.map((s) => (
            <li key={s.city}><span>{s.city.split("/")[1]}, at AQI {s.max_aqi} or lower</span><button className="link-btn" onClick={() => act(() => api.cancelSafe(endpoint, s.city), "Alert cancelled.")}>Cancel</button></li>
          ))}
        </ul>
      ) : <p className="muted">No one-time alerts.</p>}

      <h3>Quiet hours (India time)</h3>
      {!endpoint ? <p className="muted">Turn on alerts or send a test notification first.</p> : (
        <div className="quiet">
          <label><input type="checkbox" checked={!!quiet} onChange={(e) => (e.target.checked ? setQuiet(22, 7) : setQuiet(null, null))} /> Don’t disturb me</label>
          {quiet && (
            <>
              <label>From
                <select value={quiet.start} onChange={(e) => setQuiet(Number(e.target.value), quiet.end)}>
                  {HOURS.map((h) => <option key={h} value={h} disabled={h === quiet.end}>{clock(h)}</option>)}
                </select>
              </label>
              <label>to
                <select value={quiet.end} onChange={(e) => setQuiet(quiet.start, Number(e.target.value))}>
                  {HOURS.map((h) => <option key={h} value={h} disabled={h === quiet.start}>{clock(h)}</option>)}
                </select>
              </label>
            </>
          )}
        </div>
      )}
      {msg && <p className="fineprint" role="status">{msg}</p>}
    </details>
  );
}
