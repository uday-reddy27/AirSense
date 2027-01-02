// Facts about the site that the footer and the information pages share.
export const SITE = {
  owner: "Uday Reddy Kancharla",
  repo: "https://github.com/uday-reddy27/AirSense",
  issues: "https://github.com/uday-reddy27/AirSense/issues/new",
  // Put a public address here (a new one made for AirSense) and the Contact
  // and Privacy pages will show it. Empty means GitHub only.
  email: "",
  updated: "2 January 2027",
};

export const PAGES = { about: "About", faq: "FAQ", privacy: "Privacy", terms: "Terms", contact: "Contact", status: "Status" };

/** "#/privacy" or "/privacy" names an information page. "#/State/City" is a city. */
export function readPage() {
  const { hash, pathname } = window.location;
  if (hash.startsWith("#/") && hash.length > 2) {
    const rest = hash.slice(2).replace(/\/$/, "");
    return rest.includes("/") ? null : rest.toLowerCase();
  }
  const path = pathname.replace(/^\/+|\/+$/g, "");
  return path && path !== "index.html" ? path.toLowerCase() : null;
}
