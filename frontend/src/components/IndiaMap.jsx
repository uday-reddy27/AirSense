import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { band, cityKey } from "../lib";

const INDIA = [[6.2, 67.5], [36.5, 98.5]];

// OpenStreetMap standard tiles need no API key (CARTO basemaps now do).
// Dark mode is a CSS filter on the tile pane (see .map.dark in styles.css).
const TILE_URL = import.meta.env.VITE_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

function icon(c, selected) {
  const b = band(c.aqi);
  const txt = c.aqi == null ? "–" : c.aqi;
  const dark = c.aqi != null && c.aqi <= 200 ? "#0a0e1a" : "#fff";
  return L.divIcon({
    className: "pin-wrap",
    iconSize: [34, 34],
    iconAnchor: [17, 17],
    html: `<div class="pin${selected ? " sel" : ""}${c.source === "modelled" ? " est" : ""}" style="--c:${b.color};color:${dark}">${txt}</div>`,
  });
}

function stationIcon(s) {
  return L.divIcon({
    className: "pin-wrap",
    iconSize: [28, 28],
    iconAnchor: [14, 14],
    html: `<div class="pin station" style="--c:${band(s.aqi).color};color:${s.aqi <= 200 ? "#0a0e1a" : "#fff"}">${Number(s.aqi)}</div>`,
  });
}

// Station names come from the upstream feed, so they are escaped before going into a popup.
const esc = (t) => String(t).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

export default function IndiaMap({ cities, selected, onSelect, theme, wind, stations, home }) {
  const arrows = useRef(null);
  const el = useRef(null);
  const map = useRef(null);
  const tiles = useRef(null);
  const markers = useRef(new Map());
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  useEffect(() => {
    const m = L.map(el.current, { zoomControl: false, attributionControl: true, minZoom: 4, maxZoom: 11, zoomSnap: 0.25, worldCopyJump: false })
      .fitBounds(INDIA, { padding: [10, 10] });
    L.control.zoom({ position: "bottomright" }).addTo(m);
    m.attributionControl.setPrefix(false);
    map.current = m;
    const tag = () => el.current && el.current.classList.toggle("z-low", m.getZoom() < 6);
    m.on("zoomend", tag);
    tag();
    const ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(el.current);
    return () => { ro.disconnect(); m.remove(); map.current = null; markers.current.clear(); };
  }, []);

  useEffect(() => {
    el.current.classList.toggle("dark", theme === "dark");
    if (tiles.current) tiles.current.remove();
    tiles.current = L.tileLayer(TILE_URL, {
      maxZoom: 19,
      attribution: import.meta.env.VITE_TILE_ATTRIBUTION || '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map.current);
    tiles.current.bringToBack();
  }, [theme]);

  useEffect(() => {
    const m = map.current;
    const live = new Set();
    for (const c of stations ? [] : cities) {
      if (c.lat == null || c.aqi == null) continue;
      const k = cityKey(c);
      live.add(k);
      const sel = k === selected;
      const prev = markers.current.get(k);
      const sig = `${c.aqi}|${sel}`;
      if (prev) {
        if (prev.sig !== sig) { prev.marker.setIcon(icon(c, sel)); prev.sig = sig; }
        prev.marker.setZIndexOffset(sel ? 1000 : c.aqi);
      } else {
        const marker = L.marker([c.lat, c.lon], { icon: icon(c, sel), zIndexOffset: sel ? 1000 : c.aqi, keyboard: true, title: `${c.city}: AQI ${c.aqi}` })
          .on("click", () => onSelectRef.current(c))
          .addTo(m);
        markers.current.set(k, { marker, sig });
      }
    }
    for (const [k, v] of markers.current) {
      if (!live.has(k)) { v.marker.remove(); markers.current.delete(k); }
    }
  }, [cities, selected, stations]);

  useEffect(() => {
    if (!stations) return;
    const layer = L.layerGroup(stations.map((s) => L.marker([s.lat, s.lon], { icon: stationIcon(s), zIndexOffset: s.aqi, title: `${s.name}: AQI ${s.aqi}` })
      .bindPopup(`<strong>${esc(s.name)}</strong><br>AQI ${Number(s.aqi)}, ${band(s.aqi).label}`))).addTo(map.current);
    return () => { layer.remove(); };
  }, [stations]);

  // When the station view opens, start at the person's own area if we know it.
  const showing = !!stations;
  useEffect(() => {
    if (showing && home && !selected) map.current.flyTo([home.lat, home.lon], 11, { duration: 0.8 });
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
    if (c?.lat != null) map.current.flyTo([c.lat, c.lon], Math.max(map.current.getZoom(), 7), { duration: 0.8 });
    // Only recentre when the selection itself changes, not on every data refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);

  return <div ref={el} className="map" role="application" aria-label="Map of air quality across India" />;
}
