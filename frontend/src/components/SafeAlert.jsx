import { useEffect, useState } from "react";
import { BellRing } from "lucide-react";
import { api, watchSafe } from "../lib";

const LIMIT = 100; // "Satisfactory" or better

/** "Tell me when it's safe": shown while a station city is above the limit. */
export default function SafeAlert({ city }) {
  const [key, setKey] = useState(null);
  const [state, setState] = useState("idle");
  const [msg, setMsg] = useState("");

  useEffect(() => { api.features().then((f) => f.push && setKey(f.vapid_public_key)).catch(() => {}); }, []);
  useEffect(() => { setState("idle"); setMsg(""); }, [city.id]);

  if (!key || city.aqi == null || city.aqi <= LIMIT || city.source === "modelled") return null;
  const ask = async () => {
    setState("busy");
    try { await watchSafe(key, city.id, LIMIT); setState("on"); setMsg(`We'll notify you once when ${city.city} is at ${LIMIT} or lower (within 48 hours).`); }
    catch (e) { setState("idle"); setMsg(e.message); }
  };
  return (
    <div className="safe-alert">
      <button className="btn secondary" onClick={ask} disabled={state !== "idle"}><BellRing size={16} aria-hidden /> {state === "on" ? "Watching" : "Tell me when it’s safe"}</button>
      {msg && <p className="fineprint" role="status">{msg}</p>}
    </div>
  );
}
