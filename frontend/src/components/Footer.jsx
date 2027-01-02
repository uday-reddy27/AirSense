import { PAGES, SITE } from "../site";

const GROUPS = [["Learn", ["about", "faq", "status"]], ["Legal", ["privacy", "terms"]], ["Reach us", ["contact"]]];

export default function Footer({ ignored, lastHour }) {
  return (
    <footer className="foot">
      <nav aria-label="About this site" className="foot-links">
        {GROUPS.map(([title, ids]) => (
          <div key={title}>
            <h2>{title}</h2>
            {ids.map((id) => <a key={id} href={`#/${id}`}>{PAGES[id]}</a>)}
            {ids.includes("contact") && <a href={SITE.repo} target="_blank" rel="noreferrer">GitHub</a>}
          </div>
        ))}
      </nav>
      <p>
        Readings: <a href="https://www.data.gov.in/resource/real-time-air-quality-index-various-locations" target="_blank" rel="noreferrer">CPCB via data.gov.in</a> (Government Open Data License – India), plus <a href="https://openaq.org" target="_blank" rel="noreferrer">OpenAQ</a> stations where CPCB has none.
        Forecast: <a href="https://open-meteo.com/en/docs/air-quality-api" target="_blank" rel="noreferrer">Open-Meteo</a> CAMS model. Map © OpenStreetMap contributors. Dashed map squares are modelled estimates for cities with no current CPCB feed.{ignored ? ` ${ignored} readings outside plausible ranges (likely unit or sensor errors) were ignored.` : ""}
      </p>
      <p>AQI from CPCB stations is a 24-hour figure on India's National AQI scale, and a city shows the average of its stations.{lastHour && " “Last hour” is AirSense's own calculation from CPCB's hourly values, not an official AQI."} Other sites may use a different scale or source. Not for medical or emergency decisions.</p>
      <p className="foot-copy">© 2027 {SITE.owner}</p>
    </footer>
  );
}
