import { House, List, Map, MessageCircle } from "lucide-react";

const TABS = [["home", "Home", House], ["map", "Map", Map], ["cities", "Cities", List], ["ask", "Ask", MessageCircle]];

/** Thumb-reach navigation on phones. Scrolls in place so the address (and open city) stay put. */
export default function TabBar() {
  const go = (id) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  return (
    <nav className="tabbar" aria-label="Sections">
      {TABS.map(([id, label, Icon]) => <button key={id} onClick={() => go(id)}><Icon size={20} aria-hidden />{label}</button>)}
    </nav>
  );
}
