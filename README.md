# AirSense

Live air quality for India: real readings from monitoring stations, the India National AQI for each station and city, a map, a forecast and alerts.

**Live site: https://airsense-98y6.onrender.com** (free hosting, so the first visit after a quiet spell can take 30 to 50 seconds)

![Map of city air quality with the most polluted cities listed](docs/map.png)

<img src="docs/india.png" alt="National average and how many cities are at each AQI level" width="50%">

<sub>Screenshots of the live site, 30 December 2026.</sub>

## Features

- **Measured readings** from CPCB stations through [data.gov.in](https://www.data.gov.in/resource/real-time-air-quality-index-various-locations), refreshed every 10 minutes. [OpenAQ](https://openaq.org) stations and then clearly marked estimates fill the gaps.
- **Your place first:** nearest station, change since yesterday and the cleanest hour in the next 24.
- **Map and rankings:** every city and station, filters, search (`Ctrl+K` / `⌘K`), 24 hour replay, a wind layer and comparison of up to three cities.
- **Forecast:** 48 hours from the Open-Meteo CAMS model, adjusted to station readings, with its accuracy tracked against what was later measured.
- **Alerts:** web push that works with the site closed, early warnings, "tell me when it's safe" and quiet hours.
- **Ask AirSense:** answers simple questions from the site's own data using rules, not an AI chatbot.
- **Works like an app:** installable, light and dark themes, phone layout, health advice in English, Telugu and Hindi.

## Built with

| Part | Technology |
|---|---|
| Backend | Python, FastAPI, httpx, NumPy |
| Frontend | React, Vite, Leaflet, service worker |
| Storage | PostgreSQL, or SQLite when no database is set |
| Delivery | Docker, Render, GitHub Actions |
| Tests | pytest, Playwright |

## How it works

```mermaid
flowchart LR
  B[Browser<br/>React + Leaflet PWA] -->|API calls and live updates| A[FastAPI]
  A --> C[(In-memory cache)]
  C --> P[data.gov.in<br/>CPCB, measured]
  C --> O[OpenAQ<br/>measured]
  C --> M[Open-Meteo<br/>modelled]
  A --> H[(PostgreSQL / SQLite)]
```

- A background task fetches new data, so visitors read from memory and do not wait for the government server.
- If a source is down, the site keeps serving the last good data.
- Source order for each city is CPCB, then OpenAQ, then modelled. Every record says which one it came from.
- Unchanged data is not sent again (ETags), responses are compressed, and the map loads only when needed.
- The API has per-visitor rate limiting, security headers and typed responses.

## Accuracy

- A station's AQI is a **24 hour** figure on **India's** scale, and a city shows the average of its stations. Sites that use the US scale, a single station or their own sensors will show different numbers.
- A station needs at least three pollutants, including PM2.5 or PM10, to get an AQI.
- The forecast is a model, not a measurement.
- **Known limit:** the code can show a "Last hour" figure from CPCB's hourly station feed, but the live server cannot currently reach that feed, so it does not appear on the live site.
- Data can contain sensor faults. This is not medical advice.

## Run it locally

```bash
# API (Python 3.12+)
cd backend
pip install -r requirements-dev.txt
uvicorn app.main:app --reload        # http://127.0.0.1:8000

# UI (Node 20+), in a second terminal
cd frontend
npm install
npm run dev                          # http://localhost:5173
```

Without a key the app runs on labelled **sample data**. For live data, get a free key from [data.gov.in](https://www.data.gov.in) (*My Account*) and set `DATA_GOV_API_KEY` before starting the API.

### Settings

All are environment variables. Keep keys out of the repository.

| Variable | What it does |
|---|---|
| `DATA_GOV_API_KEY` | Live CPCB data |
| `OPENAQ_API_KEY` | Extra measured stations (optional) |
| `DATABASE_URL` | PostgreSQL, so history and alerts survive redeploys |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | Push alerts (`python backend/make_vapid.py`) |
| `REFRESH_SECONDS` | How often to fetch data (default 600) |
| `RATE_LIMIT_PER_MIN` | API requests per visitor per minute (default 120, `0` turns it off) |

## Tests

```bash
cd backend && pytest
cd frontend && npm run test:unit && npm run test:sw
cd frontend && npm run build && npx playwright install chromium && npm run test:e2e
```

## API

Interactive documentation is at [`/api/docs`](https://airsense-98y6.onrender.com/api/docs). The main endpoints:

| Endpoint | Returns |
|---|---|
| `GET /api/snapshot` | National summary and every city |
| `GET /api/city?state=&city=` | One city and its stations |
| `GET /api/forecast?state=&city=` | Recent and coming 48 hours |
| `GET /api/history?state=&city=&hours=` | Stored hourly AQI |
| `GET /api/nearest?lat=&lon=` | Closest city with data |
| `GET /api/health` | Status and data age |

## Deploy

The `Dockerfile` serves the API and the built UI from one process. On Render choose *New → Blueprint*, pick this repository and fill in the variables. The `Keep alive` GitHub Action pings the site so the free service sleeps less.

## Site pages and privacy

About, FAQ, Privacy, Terms and Contact live at `#/about`, `#/faq`, `#/privacy`, `#/terms` and `#/contact`, and live data status at `#/status`. Security reports: [SECURITY.md](SECURITY.md). Changes: [CHANGELOG.md](CHANGELOG.md). What data is held, for how long, and where to edit each page is in [docs/SITE-GUIDE.md](docs/SITE-GUIDE.md).

## Data and licences

CPCB data via data.gov.in under the [Government Open Data License – India](https://www.data.gov.in/government-open-data-license-india). Forecast by [Open-Meteo](https://open-meteo.com) (free for non-commercial use). Map © OpenStreetMap contributors.

The AirSense code is under the [MIT License](LICENSE). The data keeps the licences of its providers.
