# AirSense

Live air quality across India. Real-time readings from CPCB monitoring stations, the India National AQI computed per station and city, an interactive map, rankings, and a 48-hour forecast.

## What it does

- **Live CPCB data** from the official [data.gov.in real-time AQI feed](https://www.data.gov.in/resource/real-time-air-quality-index-various-locations) (hundreds of stations, refreshed in the background every 10 minutes).
- **India AQI** (CPCB sub-index method): per station, per city, and national average, with the dominant pollutant.
- **Map + rankings + search**: every city on a map, most-polluted / cleanest lists, `⌘K` / `Ctrl+K` / `/` to jump to any city, shareable links (`#/Delhi/Delhi`).
- **City detail**: pollutant breakdown, per-station readings, and a 48 h history + 48 h forecast chart (Open-Meteo CAMS model, no key needed).
- **Light and dark themes**, mobile bottom-sheet layout, keyboard accessible, respects reduced motion.

## Run it locally

```bash
# 1. API  (Python 3.12+)
cd backend
pip install -r requirements-dev.txt
uvicorn app.main:app --reload          # http://127.0.0.1:8000

# 2. UI   (Node 20+), in another terminal
cd frontend
npm install
npm run dev                            # http://localhost:5173  (proxies /api to :8000)
```

Without a key the app shows clearly-labelled **sample data** (a banner says so). For live data:

1. Register free at [data.gov.in](https://www.data.gov.in), then copy your API key from *My Account*.
2. `export DATA_GOV_API_KEY=your_key` before starting the API.

Run the tests: `cd backend && pytest`.

## Deploy free (single container)

The Dockerfile builds the UI and serves it and the API from one small Python process.

**Render (free web service)**: *New → Blueprint →* pick this repo (it reads `render.yaml`), then set `DATA_GOV_API_KEY` in the dashboard.
Free services sleep after ~15 min idle, so the first visit after a pause takes about 30–50 s to wake.

Other hosts that run a Dockerfile and inject `$PORT` (Hugging Face Spaces, Koyeb, Fly.io) work the same way.

## Architecture

```
browser ── /api/snapshot (ETag, polled every 60 s) ──┐
        ── /api/city, /api/forecast (on demand)      ├─ FastAPI ── cache (stale-while-revalidate) ── data.gov.in (CPCB)
        ── static UI (hashed assets, 1-year cache)   ┘                  └─ forecast (1 h cache) ── Open-Meteo
```

- A background task refreshes CPCB data every `REFRESH_SECONDS`; users always read from memory, never wait on the upstream.
- Concurrent requests share one upstream fetch; stale data is served if CPCB is briefly down.
- `/api/snapshot` uses ETags, so unchanged polls return `304` with no body; responses are gzip-compressed.
- The UI is ~55 kB gzip of app code + React; the map (Leaflet) loads lazily.

| Endpoint | Purpose |
|---|---|
| `GET /api/snapshot` | National summary + every city |
| `GET /api/city?state=&city=` | One city plus its stations |
| `GET /api/forecast?state=&city=` | 48 h history + 48 h forecast |
| `GET /api/health` | Liveness and data age |
| `GET /api/docs` | Interactive API docs |

## Accuracy notes

- The AQI shown is an **instant estimate** from hourly feed values using the CPCB breakpoints. The official CPCB bulletin averages PM over 24 h and O₃/CO over 8 h, so figures can differ.
- Stations need ≥ 3 pollutants including PM2.5 or PM10 to get an AQI (CPCB rule); others show "–".
- The forecast is modelled (CAMS), not station data, and is converted with the same AQI breakpoints.
- Feed data is shown as published and can contain sensor faults; it is not medical advice.

## What changed in v2

This version replaces the original v1 (Postgres, XGBoost forecasting, auth layer, Docker Compose, 8-tab dashboard; still in git history on `main`) with a smaller system built around real CPCB data. The v1 model predicted a *provider-derived AQI proxy* trained partly on simulated data, so it was removed rather than presented as an official AQI forecast.

## Data and licences

CPCB data via data.gov.in, under the [Government Open Data License – India](https://www.data.gov.in/government-open-data-license-india). Forecast: [Open-Meteo](https://open-meteo.com) (free for non-commercial use). Map tiles © OpenStreetMap contributors (standard tile server, light use; see the OSM tile usage policy before scaling up).
