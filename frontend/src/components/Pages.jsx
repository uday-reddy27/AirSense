// About, FAQ, Privacy, Terms, Contact and "page not found".
// Privacy describes what the code does: change it whenever data handling changes.
import { useState } from "react";
import { forgetMe, SCALE } from "../lib";
import { PAGES, SITE } from "../site";

const Out = ({ href, children }) => <a href={href} target="_blank" rel="noreferrer">{children}</a>;
const Mail = () => <a href={`mailto:${SITE.email}`}>{SITE.email}</a>;

function About() {
  return (
    <>
      <p>AirSense shows how clean the air is in Indian cities, what may happen next, and alerts you when a saved city turns bad. It is an independent project, not a government site.</p>
      <h2>Where the numbers come from</h2>
      <ul>
        <li><strong>Readings:</strong> monitoring stations of the Central Pollution Control Board (CPCB), through data.gov.in.</li>
        <li><strong>Gaps:</strong> OpenAQ stations where CPCB has none. Dashed map squares are model estimates, not measurements.</li>
        <li><strong>Forecast:</strong> the Open-Meteo air quality model (CAMS), adjusted to the latest station reading. It is an estimate.</li>
      </ul>
      <h2>How to read the number</h2>
      <p>The AQI from CPCB is based on the last 24 hours, on India's National AQI scale. A city shows the average of its stations.</p>
      <table>
        <thead><tr><th>Level</th><th>AQI</th></tr></thead>
        <tbody>
          {SCALE.map((b, i) => <tr key={b.label}><td><i style={{ background: b.color }} />{b.label}</td><td>{i ? SCALE[i - 1].max + 1 : 0} to {b.max}</td></tr>)}
        </tbody>
      </table>
      <h2>How good is the forecast?</h2>
      <p>The site compares its forecasts with later readings and also with the simple guess that nothing changes. You can see the live results under “How accurate is the forecast?” on the home page (the Ask tab on phones).</p>
    </>
  );
}

const QUESTIONS = [
  ["Why does another website show a different AQI?", "Many sites use the US scale, or a single sensor, or the current hour. AirSense uses India's scale and CPCB's 24-hour figure, averaged over a city's stations."],
  ["How often does it update?", "The server checks for new readings about every 10 minutes. CPCB publishes hourly and is sometimes hours late, so look at the “updated” time."],
  ["My town has no station. What do I see?", "Search for it. You get a model estimate, clearly marked as modelled."],
  ["Is Ask AirSense an AI chatbot?", "No. It answers with simple rules using this site's readings and forecast."],
  ["How do alerts work?", "Open a city, tap the star, then turn on alerts. Your browser delivers the notification. It can be late or missed, so do not depend on it for health emergencies."],
  ["How do I stop alerts or delete my data?", "Turn off push alerts in the Alerts section, or use the delete button on the Privacy page."],
  ["The first visit was slow. Why?", "The site runs on free hosting that can go to sleep. The first request wakes it."],
];

function Faq() {
  return QUESTIONS.map(([q, a]) => <details key={q}><summary>{q}</summary><p>{a}</p></details>);
}

function DeleteData() {
  const [sure, setSure] = useState(false);
  const [msg, setMsg] = useState("");
  const run = async () => {
    setSure(false);
    setMsg("Deleting…");
    try {
      await forgetMe();
      window.location.reload();
    } catch (e) { setMsg(`Nothing was removed from this browser. ${e.message}`); }
  };
  return (
    <div className="delete-data">
      {sure ? (
        <>
          <p>This removes your alerts from the server, and your saved cities and settings from this browser. It cannot be undone.</p>
          <button className="btn" onClick={run}>Delete it all</button>
          <button className="btn" onClick={() => setSure(false)}>Keep my data</button>
        </>
      ) : <button className="btn" onClick={() => setSure(true)}>Delete my data</button>}
      {msg && <p role="status">{msg}</p>}
    </div>
  );
}

function Privacy() {
  return (
    <>
      <p>AirSense has no accounts, no ads and no analytics or tracking scripts. This page says what is kept and why.</p>
      <h2>Kept in your browser</h2>
      <p>Saved cities, alert level, theme, language, health profile, your last located position and city, and a copy of the site and latest readings for offline use.</p>
      <h2>Sent to our server</h2>
      <ul>
        <li><strong>Location</strong>, only if you allow it: rounded to about 1 km, to find the nearest city. It is not saved in our database.</li>
        <li><strong>Searches and questions:</strong> the town or question you type, to answer it. A town search is passed to Open-Meteo to find the place.</li>
        <li><strong>Health profile:</strong> if you pick one (such as asthma), it is sent when asking for advice. It is not saved in our database.</li>
        <li><strong>Error reports:</strong> if a screen crashes, the error text and page address.</li>
        <li><strong>IP address:</strong> used to limit abuse.</li>
      </ul>
      <p>Our hosting provider keeps request logs, which can include your IP address and the text above.</p>
      <h2>If you turn on alerts</h2>
      <p>The database stores your browser's push address and keys, the cities and levels you chose, quiet hours, one-time “safe now” requests and a record of early warnings sent to you. Notifications travel through your browser maker's push service (for example Google, Mozilla, Apple or Microsoft).</p>
      <table>
        <thead><tr><th>What</th><th>How long it is kept</th></tr></thead>
        <tbody>
          <tr><td>City alerts and quiet hours</td><td>Until you turn them off or delete them</td></tr>
          <tr><td>One-time “safe now” request</td><td>Until sent or cancelled, otherwise removed after 48 hours</td></tr>
          <tr><td>Early warning record</td><td>60 days</td></tr>
        </tbody>
      </table>
      <h2>Other services involved</h2>
      <p>Render hosts the site and Neon hosts the database. Map pictures load directly from OpenStreetMap, which therefore sees your IP address (<Out href="https://osmfoundation.org/wiki/Privacy_Policy">their policy</Out>). We do not sell your data.</p>
      <h2>Your choices</h2>
      <p>You can use the site without sharing location or turning on alerts. The button below deletes what is held for this browser. Request logs are not removed by it. If you already cleared your browser data, we can no longer match the alert records to you from here.</p>
      <DeleteData />
      <h2>Questions or complaints</h2>
      <p>{SITE.email ? <>Write to <Mail />.</> : <>Use the <a href="#/contact">Contact page</a>.</>} If this policy changes, the date on this page changes too.</p>
    </>
  );
}

function Terms() {
  return (
    <>
      <p>By using AirSense you agree to these terms. If you do not, please do not use the site.</p>
      <h2>Information only</h2>
      <p>AirSense is a free, independent project. It is not medical, safety or legal advice, and not an official government service. For health decisions, ask a doctor. In an emergency, contact emergency services.</p>
      <h2>No guarantee of accuracy or uptime</h2>
      <p>Readings come from other organisations and can be late, wrong or missing. Estimates and forecasts can be wrong. Alerts can arrive late or not at all. The site may be slow, change or stop at any time. It is provided “as is”.</p>
      <h2>Fair use</h2>
      <p>Do not try to break into, overload or disrupt the site, or get around its request limits. Automated heavy use may be blocked.</p>
      <h2>Data and code from others</h2>
      <p>CPCB data is shared under the Government Open Data License – India. Map data is © OpenStreetMap contributors. Forecasts use Open-Meteo, and gap data uses OpenAQ. Their own terms apply. The AirSense code is on <Out href={SITE.repo}>GitHub</Out> under the MIT License.</p>
      <h2>Responsibility</h2>
      <p>As far as the law allows, the maker of AirSense is not liable for loss or harm from using, or being unable to use, the site.</p>
      <h2>Changes and law</h2>
      <p>These terms may change, and the date on this page will show it. The laws of India apply.</p>
    </>
  );
}

function Contact() {
  return (
    <>
      <p>Found a wrong reading, a broken screen or have an idea? We would like to hear it.</p>
      {SITE.email && <p>Email: <Mail /></p>}
      <p><Out href={SITE.issues}>Open a request on GitHub</Out> (needs a free GitHub account).</p>
      <p><strong>GitHub requests are public.</strong> Do not include your address, phone number or other personal details.</p>
      <h2>Reporting a wrong reading</h2>
      <p>Tell us the city, the number you saw, the time, and what you compared it with.</p>
    </>
  );
}

function NotFound() {
  return <p>There is nothing at this address. <a href="#/">Go to the home page</a>.</p>;
}

const BODY = { about: About, faq: Faq, privacy: Privacy, terms: Terms, contact: Contact };

export default function Page({ name }) {
  const Body = BODY[name] || NotFound;
  return (
    <main id="page" className="page card" tabIndex={-1}>
      <h1>{PAGES[name] || "Page not found"}</h1>
      {(name === "privacy" || name === "terms") && <p className="muted">Last updated {SITE.updated}</p>}
      <Body />
    </main>
  );
}
