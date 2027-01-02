import { Github } from "lucide-react";
import { PAGES, SITE } from "../site";
import Logo from "./Logo";

const Out = ({ href, children, ...rest }) => <a href={href} target="_blank" rel="noreferrer" {...rest}>{children}</a>;
const Links = ({ ids, label, className }) => (
  <nav aria-label={label} className={className}>
    {ids.map((id) => <a key={id} href={`#/${id}`}>{PAGES[id]}</a>)}
  </nav>
);

export default function Footer() {
  return (
    <footer className="foot">
      <div className="foot-row">
        <span className="foot-brand"><Logo size={32} />AirSense</span>
        <Links ids={["about", "faq", "status", "contact"]} label="About this site" className="foot-links" />
        <Out href={SITE.repo} className="icon-btn foot-social" aria-label="AirSense on GitHub" title="AirSense on GitHub"><Github size={18} aria-hidden /></Out>
      </div>
      <div className="foot-row foot-base">
        <p className="foot-data">
          Data: <Out href="https://www.data.gov.in/resource/real-time-air-quality-index-various-locations">CPCB via data.gov.in</Out> · <Out href="https://openaq.org">OpenAQ</Out> · <Out href="https://open-meteo.com/en/docs/air-quality-api">Open-Meteo</Out>
        </p>
        <Links ids={["terms", "privacy"]} label="Legal" className="foot-legal" />
        <p className="foot-copy">© 2027 {SITE.owner}</p>
      </div>
    </footer>
  );
}
