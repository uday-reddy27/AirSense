# Site guide: pages, privacy and upkeep

## Pages

| Address | What it is |
|---|---|
| `/` | Dashboard |
| `#/about` | Data sources, how to read the AQI, forecast |
| `#/faq` | Common questions |
| `#/privacy` | Privacy policy and the "Delete my data" button |
| `#/terms` | Terms of use and disclaimer |
| `#/contact` | How to report a problem |
| `#/status` | Live state of the data sources |
| any other single word | "Page not found" |

`/privacy` (without `#`) also works. City links look like `#/State/City`.

## Where to change things

| To change | Edit |
|---|---|
| Owner name, contact email, "last updated" date | `frontend/src/site.js` |
| Text of the pages | `frontend/src/components/Pages.jsx` |
| Footer | `frontend/src/components/Footer.jsx` |
| Header links | `<nav className="top-nav">` in `frontend/src/App.jsx` |
| Link preview picture (1200 × 630) | `frontend/public/og.png` |
| Site address used in link previews | `frontend/index.html` |

To show a contact email, set `email` in `site.js`. Use an address made for this
project, because it will be public.

## What data is held

| Data | Where | Kept for | Code |
|---|---|---|---|
| Saved cities, settings, last position | Visitor's browser | Until deleted | `lib.js`, `Home.jsx` |
| Location for "nearest city" (about 1 km) | Sent to server, not stored in the database | Request logs only | `api.js`, `main.py` |
| Health profile, if chosen | Browser; sent with advice requests, not stored in the database | Request logs only | `CityPanel.jsx`, `live.py` |
| Alert subscriptions, quiet hours | Database | Until turned off or deleted | `notify.py` |
| One-time "safe now" requests | Database | 48 hours at most | `smart_alerts.py` |
| Early warning records | Database | 60 days | `smart_alerts.py` |
| Hourly city readings (not personal) | Database | 35 days | `history.py` |
| IP address | Memory for rate limits; server and host logs | Short-lived; per host policy | `ratelimit.py`, `security.py` |

The clean-up of old rows runs with the regular data refresh.

`POST /api/push/forget` with `{"endpoint": "..."}` deletes every alert row for
one device. The button on the Privacy page calls it.

## Before each release

1. Tests pass: `pytest -q`, `npm run build`, `npm run test:e2e`.
2. Add a line to `CHANGELOG.md`.
3. If data handling changed, update the Privacy page and the table above.
4. After deploying, open `#/status` and check the data source.

## Keep it honest

- If you collect anything new, add it to the Privacy page and this table in the same change.
- If you add analytics or ads, the "no tracking" sentence must change first.
- The policy and terms are plain-language drafts, not legal advice. India's Digital
  Personal Data Protection Rules, 2025 bring notice and security duties into force
  in May 2027, so review the pages before then.
- GitHub contact requests are public.
