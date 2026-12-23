import { useEffect, useState } from "react";
import { Bell } from "lucide-react";
import { api, disablePush, enablePush } from "../lib";

/** Alerts that arrive with the site closed. Hidden until the server has push keys. */
export default function PushToggle({ cities, threshold }) {
  const [key, setKey] = useState(null);
  const [on, setOn] = useState(() => { try { return localStorage.getItem("airsense-push") === "1"; } catch { return false; } });
  const [msg, setMsg] = useState("");

  useEffect(() => { api.features().then((f) => f.push && setKey(f.vapid_public_key)).catch(() => {}); }, []);
  const remember = (value) => { setOn(value); try { localStorage.setItem("airsense-push", value ? "1" : "0"); } catch { /* private mode */ } };

  // Keep the server's copy in step with the saved cities and threshold.
  useEffect(() => {
    if (!on || !key) return;
    (cities.length ? enablePush(key, cities, threshold) : disablePush().then(() => remember(false))).catch((e) => setMsg(e.message));
  }, [on, key, cities.join(","), threshold]);

  if (!key) return null;
  const toggle = async () => {
    setMsg("");
    try {
      if (on) { await disablePush(); remember(false); }
      else { await enablePush(key, cities, threshold); remember(true); }
    } catch (e) { setMsg(e.message); }
  };
  return (
    <>
      <button className="link-btn" onClick={toggle} aria-pressed={on}><Bell size={14} aria-hidden /> {on ? "Turn off push alerts" : "Alerts and early warnings"}</button>
      {msg && <span className="muted" role="status">{msg}</span>}
    </>
  );
}
