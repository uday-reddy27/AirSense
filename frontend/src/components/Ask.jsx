import { useState } from "react";
import { api } from "../lib";

export default function Ask() {
  const [q, setQ] = useState("");
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (e) => {
    e.preventDefault();
    if (q.trim().length < 3) return;
    setBusy(true);
    try { setReply((await api.ask(q.trim())).answer); } catch (err) { setReply(err.message); }
    setBusy(false);
  };
  return (
    <section className="card ask" aria-label="Ask AirSense">
      <h3>Ask AirSense</h3>
      <form onSubmit={send}>
        <input value={q} maxLength={200} onChange={(e) => setQ(e.target.value)} placeholder="Is it safe to jog in Hyderabad at 6 pm?" aria-label="Your question" />
        <button className="tool" disabled={busy}>{busy ? "Checking…" : "Ask"}</button>
      </form>
      <p className="answer" role="status">{reply}</p>
      <p className="fineprint">Answers come from this site's readings and forecast using simple rules, not an AI chatbot.</p>
    </section>
  );
}
