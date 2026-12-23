import { useEffect, useState } from "react";
import { Pause, Play, Wind } from "lucide-react";
import IndiaMap from "./IndiaMap";
import { api, band } from "../lib";

/** The map plus a 24-hour replay of stored readings and an optional wind layer. */
export default function LiveMap({ cities, ...props }) {
  const [frames, setFrames] = useState(null);
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [wind, setWind] = useState(null);
  const [note, setNote] = useState("");

  const toggleReplay = async () => {
    if (frames) { setFrames(null); setPlaying(false); return; }
    try {
      const { frames: found } = await api.replay();
      if (found.length < 2) { setNote("Replay needs at least two hours of stored data. Try again later."); return; }
      setFrames(found); setIndex(0); setPlaying(true); setNote("");
    } catch (e) { setNote(e.message); }
  };
  const toggleWind = async () => {
    if (wind) { setWind(null); return; }
    try { setWind((await api.wind()).arrows); setNote(""); } catch (e) { setNote(e.message); }
  };

  useEffect(() => {
    if (!playing || !frames) return;
    const id = setInterval(() => setIndex((i) => (i + 1) % frames.length), 700);
    return () => clearInterval(id);
  }, [playing, frames]);

  const frame = frames?.[index];
  const shown = frame ? cities.map((c) => ({ ...c, aqi: frame.aqi[c.id] ?? null, color: band(frame.aqi[c.id]).color })) : cities;

  return (
    <>
      <IndiaMap cities={shown} wind={wind} {...props} />
      <div className="map-tools">
        <button className="tool" onClick={toggleReplay} aria-pressed={!!frames}>{frames ? "Back to live" : "Replay 24 h"}</button>
        <button className="tool" onClick={toggleWind} aria-pressed={!!wind}><Wind size={14} aria-hidden /> Wind</button>
        {frames && (
          <>
            <button className="tool" onClick={() => setPlaying((p) => !p)} aria-label={playing ? "Pause replay" : "Play replay"}>{playing ? <Pause size={14} /> : <Play size={14} />}</button>
            <input type="range" min="0" max={frames.length - 1} value={index} onChange={(e) => { setPlaying(false); setIndex(Number(e.target.value)); }} aria-label="Replay time" />
            <span className="tool-time">{new Date(frame.t).toLocaleString("en-IN", { weekday: "short", hour: "numeric" })}</span>
          </>
        )}
        {note && <span className="tool-time" role="status">{note}</span>}
      </div>
    </>
  );
}
