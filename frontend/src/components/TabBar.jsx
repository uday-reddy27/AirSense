import { Bell, House, List, Map, MessageCircle } from "lucide-react";

const TABS = [["home", "Home", House], ["map", "Map", Map], ["cities", "Cities", List], ["alerts", "Alerts", Bell], ["ask", "Ask", MessageCircle]];

/** Phone navigation: each tab is its own screen. The address (and open city) stays put. */
export default function TabBar({ view, onView, saved }) {
  return (
    <nav className="tabbar" aria-label="Sections">
      {TABS.map(([id, label, Icon]) => (
        <button key={id} onClick={() => onView(id)} aria-current={view === id ? "page" : undefined}>
          <Icon size={20} aria-hidden />{label}
          {id === "alerts" && saved > 0 && <b aria-hidden>{saved}</b>}
        </button>
      ))}
    </nav>
  );
}
