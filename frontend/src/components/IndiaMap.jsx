import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { band, cityKey } from "../lib";

const INDIA = [[6.2, 67.5], [36.5, 98.5]];

// OpenStreetMap standard tiles need no API key (CARTO basemaps now do).
// Dark mode is a CSS filter on the tile pane (see .map.dark in styles.css).
const TILE_URL = import.meta.env.VITE_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

// Markers are drawn on one canvas, not as hundreds of page elements, so phones can pan and zoom smoothly.
const Block = L.CircleMarker.extend({
  _updatePath() {
    const r = this._renderer;
    if (!r._drawing || this._empty()) return;
    const ctx = r._ctx;
    const { x, y } = this._point;
    const { radius, color, text, est, sel } = this.options;
    const side = radius * 2;
    const ink = est ? "#111827" : text !== "–" && Number(text) <= 200 ? "#0d1117" : "#fff";
    ctx.setLineDash(est ? [3, 2] : []);
    ctx.fillStyle = est ? "#fff" : color;
    ctx.fillRect(x - radius, y - radius, side, side);
    ctx.lineWidth = sel ? 3 : est ? 2 : 1;
    ctx.strokeStyle = sel ? "#fff" : est ? color : "#0d1117";
    ctx.strokeRect(x - radius, y - radius, side, side);
    if (sel) { ctx.lineWidth = 2; ctx.strokeStyle = "#0d1117"; ctx.strokeRect(x - radius - 2.5, y - radius - 2.5, side + 5, side + 5); }
    ctx.setLineDash([]);
    if (radius >= 11) {
      ctx.fillStyle = ink;
      ctx.font = "700 11px 'Space Grotesk Variable', system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(text, x, y + 0.5);
    }
  },
});

// Small blocks over the whole country; numbered blocks once zoomed in.
const radiusFor = (zoom, sel) => (sel ? 15 : zoom < 6 ? 6 : 13);

function look(c, sel) {
  return { color: band(c.aqi).color, text: c.aqi == null ? "–" : String(Number(c.aqi)), est: c.source === "modelled", sel };
}

// Names come from the upstream feed, so they are escaped before going into a popup or tooltip.
const esc = (t) => String(t).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

export default function IndiaMap({ cities, selected, onSelect, theme, wind, stations, home }) {
  const arrows = useRef(null);
  const el = useRef(null);
  const map = useRef(null);
  const tiles = useRef(null);
  const markers = useRef(new Map());
  const onSelectRef = useRef(onSelect);
  const renderer = useRef(null);
  const pending = useRef(null); // a camera move requested while the map screen was hidden
  onSelectRef.current = onSelect;

  useEffect(() => {
    const m = L.map(el.current, { zoomControl: false, attributionControl: true, minZoom: 4, maxZoom: 11, zoomSnap: 0.25, worldCopyJump: false })
      .fitBounds(INDIA, { padding: [10, 10] });
    L.control.zoom({ position: "bottomright" }).addTo(m);
    m.attributionControl.setPrefix(false);
    map.current = m;
    renderer.current = L.canvas({ padding: 0.3, tolerance: 6 });
    m.on("zoomend", () => m.eachLayer((l) => { if (l instanceof Block) l.setRadius(radiusFor(m.getZoom(), l.options.sel)); }));
    const ro = new ResizeObserver(() => {
      if (!el.current?.clientWidth) return; // hidden behind another phone tab
      m.invalidateSize();
      if (pending.current) { m.setView(...pending.current, { animate: false }); pending.current = null; }
    });
    ro.observe(el.current);
    return () => { ro.disconnect(); m.remove(); map.current = null; markers.current.clear(); };
  }, []);

  useEffect(() => {
    el.current.classList.toggle("dark", theme === "dark");
    if (tiles.current) tiles.current.remove();
    tiles.current = L.tileLayer(TILE_URL, {
      maxZoom: 19,
      keepBuffer: 1,
      updateWhenZooming: false,
      attribution: import.meta.env.VITE_TILE_ATTRIBUTION || '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map.current);
    tiles.current.bringToBack();
  }, [theme]);

  const move = (center, zoom) => {
    if (!el.current.clientWidth) pending.current = [center, zoom];
    else map.current.setView(center, zoom);
  };

  useEffect(() => {
    const m = map.current;
    const live = new Set();
    // Worst air is added last so it is drawn on top.
    for (const c of stations ? [] : [...cities].sort((a, b) => a.aqi - b.aqi)) {
      if (c.lat == null || c.aqi == null) continue;
      const k = cityKey(c);
      live.add(k);
      const sel = k === selected;
      const sig = `${c.aqi}|${sel}|${c.source}`;
      const prev = markers.current.get(k);
      if (prev) {
        if (prev.sig !== sig) {
          L.setOptions(prev.marker, look(c, sel));
          prev.marker.setRadius(radiusFor(m.getZoom(), sel));
          prev.sig = sig;
        }
      } else {
        const marker = new Block([c.lat, c.lon], { renderer: renderer.current, radius: radiusFor(m.getZoom(), sel), ...look(c, sel) })
          .bindTooltip(() => `${esc(c.city)}: AQI ${marker.options.text}`, { direction: "top" })
          .on("click", () => onSelectRef.current(c))
          .addTo(m);
        markers.current.set(k, { marker, sig });
      }
      if (sel) markers.current.get(k).marker.bringToFront();
    }
    for (const [k, v] of markers.current) {
      if (!live.has(k)) { v.marker.remove(); markers.current.delete(k); }
    }
    // Read by the browser tests, which cannot see inside a canvas.
    el.current.dataset.cities = markers.current.size;
  }, [cities, selected, stations]);

  useEffect(() => {
    el.current.dataset.stations = stations ? stations.length : 0;
    if (!stations) return;
    const zoom = map.current.getZoom();
    const layer = L.layerGroup([...stations].sort((a, b) => a.aqi - b.aqi).map((s) => new Block([s.lat, s.lon], { renderer: renderer.current, radius: radiusFor(zoom), ...look(s) })
      .bindPopup(`<strong>${esc(s.name)}</strong><br>AQI ${Number(s.aqi)}, ${band(s.aqi).label}`))).addTo(map.current);
    return () => { layer.remove(); };
  }, [stations]);

  // When the station view opens, start at the person's own area if we know it.
  const showing = !!stations;
  useEffect(() => {
    if (showing && home && !selected) move([home.lat, home.lon], 11);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showing]);

  useEffect(() => {
    arrows.current?.remove();
    arrows.current = L.layerGroup((wind || []).map((w) => L.marker([w.lat, w.lon], {
      interactive: false, keyboard: false, zIndexOffset: -1000,
      // Meteorological direction is where the wind comes from; the arrow points where it goes.
      icon: L.divIcon({ className: "wind", iconSize: [28, 28], html: `<span style="transform:rotate(${w.from_deg + 180}deg);font-size:${Math.min(26, 13 + w.speed / 2)}px">↑</span>` }),
    }))).addTo(map.current);
  }, [wind]);

  useEffect(() => {
    if (!selected) return;
    const c = cities.find((x) => cityKey(x) === selected);
    if (c?.lat != null) move([c.lat, c.lon], Math.max(map.current.getZoom(), 7));
    // Only recentre when the selection itself changes, not on every data refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  return <div ref={el} className="map" role="application" aria-label="Map of air quality across India" />;
}
