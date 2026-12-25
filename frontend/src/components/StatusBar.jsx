import { RefreshCw } from "lucide-react";
import { timeAgo } from "../lib";

const STATE = {
  live: ["Connected", "New readings appear on their own"],
  reconnecting: ["Reconnecting", "Still checking every minute"],
  offline: ["Offline", "Showing the last readings on this device"],
};

/** Tells the person whether what they see is current, and lets them check now. */
export default function StatusBar({ state, readingAt, changed, checking, onRefresh }) {
  const [title, hint] = STATE[state];
  return (
    <div className={`status ${state}`} role="status">
      <span className="status-state"><i aria-hidden />{title}</span>
      <span className="status-note">{changed > 0 ? `${changed} ${changed === 1 ? "city" : "cities"} changed in the last update` : hint}</span>
      <span className="status-age">{readingAt ? `Readings ${timeAgo(readingAt)}` : "Waiting for readings"}</span>
      <button onClick={onRefresh} disabled={checking || state === "offline"} aria-label="Check for new readings">
        <RefreshCw size={15} className={checking ? "spin" : ""} aria-hidden /><span>Refresh</span>
      </button>
    </div>
  );
}
