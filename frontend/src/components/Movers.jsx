import { useState } from "react";
import { TrendingDown, TrendingUp } from "lucide-react";
import { movers } from "../live";
import { band } from "../lib";

const SPANS = [[1, "1 hour"], [6, "6 hours"], [24, "24 hours"]];

function Column({ title, Icon, rows, empty, onOpen }) {
  return (
    <div className="movers-col">
      <h3><Icon size={16} aria-hidden /> {title}</h3>
      {!rows.length ? <p className="empty-line">{empty}</p> : (
        <ul>
          {rows.map(({ city, delta }) => (
            <li key={city.id}>
              <button onClick={() => onOpen(city)}>
                <span>{city.city}</span>
                <b className={delta > 0 ? "worse" : "better"}>{delta > 0 ? "+" : "−"}{Math.abs(delta)}</b>
                <strong style={{ background: band(city.aqi).color, color: band(city.aqi).on }}>{city.aqi}</strong>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Where the air is getting worse or better, from stored hourly readings. */
export default function Movers({ cities, frames, now, onOpen }) {
  const [hours, setHours] = useState(1);
  const found = movers(cities, frames, hours, now);
  return (
    <section className="card movers" aria-label="What is changing">
      <header>
        <h2>What’s changing</h2>
        <div className="seg" role="group" aria-label="Compare with">
          {SPANS.map(([h, label]) => <button key={h} aria-pressed={hours === h} onClick={() => setHours(h)}>{label}</button>)}
        </div>
      </header>
      {!found ? <p className="empty-line">No stored readings from {hours === 1 ? "1 hour" : `${hours} hours`} ago yet. This fills in as the server collects them.</p> : (
        <div className="movers-grid">
          <Column title="Getting worse" Icon={TrendingUp} rows={found.up} empty="No city has risen." onOpen={onOpen} />
          <Column title="Getting better" Icon={TrendingDown} rows={found.down} empty="No city has fallen." onOpen={onOpen} />
        </div>
      )}
    </section>
  );
}
