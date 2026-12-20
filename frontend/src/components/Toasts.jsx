import { X } from "lucide-react";

export default function Toasts({ items, onDismiss }) {
  return (
    <div className="toasts" aria-live="polite" aria-atomic="false">
      {items.map((t) => (
        <div key={t.id} className={`toast ${t.kind || ""}`} role="status">
          <span>{t.text}</span>
          <button className="icon-btn sm" onClick={() => onDismiss(t.id)} aria-label="Dismiss"><X size={14} /></button>
        </div>
      ))}
    </div>
  );
}
