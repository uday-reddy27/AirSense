
import React, {
  useEffect,
  useRef,
  useState
} from "react";

import { createRoot } from "react-dom/client";

import {
  Activity,
  Wind,
  MapPin,
  Map as MapIcon,
  BellRing,
  Search,
  RefreshCw,
  ArrowUpRight,
  CloudSun,
  Droplets,
  Gauge,
  FlaskConical,
  History,
  LayoutDashboard,
  Info,
  Database,
  BrainCircuit,
  Clock3,
  Menu,
  X,
  AlertCircle,
  CheckCircle
} from "lucide-react";

import {
  ResponsiveContainer,
  AreaChart,
  Area,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  BarChart,
  Bar,
  Legend
} from "recharts";

import {
  PollutionMap,
  MonitoringPage
} from "./GeoWorkspace";

import AnalyticsWorkspace from "./AnalyticsWorkspace";
import CpcbWorkspace from "./CpcbWorkspace";
import NationwideWorkspace from "./NationwideWorkspace";
import SatelliteWorkspace from "./SatelliteWorkspace";

import { SecurityGate, SessionControls, usePublicAccess } from "./SecurityGate";

import "./style.css";
import "./workspace.css";
import "./observatory.css";
import "./studio.css";
import "./atlas.css";
import { MotionConfig } from "motion/react";
import { WorkspaceCommand, StudioReveal } from "./StudioUI";
import { useThemePreference, ThemeControl, LoadingCards, ObservationStatus } from "./WorkspaceUI";
import { TRAINED_CITIES as trainedCities, canonicalCity, browserStorage, readPreference, writePreference, CITY_KEY } from "./uiPreferences";


// ================================================
// 1. APPLICATION CONFIGURATION
// ================================================

const fields = [
  ["pm25", "PM2.5", "µg/m³", 45],
  ["pm10", "PM10", "µg/m³", 85],
  ["no2", "NO₂", "µg/m³", 25],
  ["so2", "SO₂", "µg/m³", 10],
  ["co", "CO", "µg/m³", 550],
  ["o3", "O₃", "µg/m³", 35],
  ["temperature", "Temperature", "°C", 28],
  ["humidity", "Humidity", "%", 60],
  ["wind_speed", "Wind speed", "m/s", 3],
  ["pressure", "Pressure", "hPa", 1010]
];

const bands = [
  ["Good", 50, "#32ad7e"],
  ["Satisfactory", 100, "#8bb64b"],
  ["Moderate", 200, "#e2ad37"],
  ["Poor", 300, "#ec853e"],
  ["Very poor", 400, "#db6261"],
  ["Severe", 500, "#a64d76"]
];

const nav = [
  { group: "Explore", pages: [["Nationwide AQI", MapIcon, "Air quality"], ["CPCB stations", Database, "CPCB observations"], ["Satellite", Activity, "Satellite observations"]] },
  { group: "Forecast laboratory", pages: [["Overview", LayoutDashboard, "Six-city overview"], ["Temporal forecast", Activity, "24-hour forecast"], ["Pollution map", MapIcon, "Saved forecast map"], ["Predict AQI", FlaskConical, "Manual prediction"]] },
  { group: "Operations & research", pages: [["Monitoring & alerts", BellRing, "Monitoring & alerts"], ["Advanced analytics", Activity, "Analytics"], ["History", History, "History"], ["Model insights", BrainCircuit, "Model evaluation"]] }
];

const headings = {
  "Satellite": ["Satellite observations", "Explore quality-filtered atmospheric columns from Copernicus Sentinel-5P."],
  "Nationwide AQI": ["Air quality across India", "Explore CAMS model estimates and nearby ground-station observations."],
  "CPCB stations": ["Official ground-station data", "Explore CPCB-origin pollutant records, timestamps and source quality."],
  "Overview": [
    "Six-city forecast overview",
    "Experimental OpenWeather-derived AQI proxy and the existing XGBoost model."
  ],

  "Predict AQI": [
    "Manual model prediction",
    "Explore environmental scenarios using the original ten-input model."
  ],

  "Temporal forecast": [
    "Experimental 24-hour forecast",
    "Explore 24-hour forecasts based on recent environmental history."
  ],

  "Pollution map": [
    "Saved forecast map",
    "Explore saved AQI proxy forecasts across six Indian cities."
  ],

  "Monitoring & alerts": [
    "Monitoring & alerts",
    "Review hourly monitoring attempts and air quality forecast alerts."
  ],

  "Advanced analytics": [
    "Forecast analytics",
    "Historical trends, model evaluation and downloadable reports."
  ],

  "History": [
    "Prediction history",
    "Review advanced forecasts and previous experimental predictions."
  ],

  "Model insights": [
    "Model evaluation",
    "Explore advanced machine learning evaluation and feature importance."
  ]
};


// ================================================
// 2. UTILITY FUNCTIONS
// ================================================

function colorFor(value) {
  return bands.find(b => value <= b[1])?.[2]
    || "#a64d76";
}

function stamp(value) {
  if (!value) return "—";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "—";
  }

  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit"
  });
}

function nfmt(value) {
  if (
    value === null
    || value === undefined
    || !Number.isFinite(Number(value))
  ) {
    return "—";
  }

  return Number(value).toLocaleString(
    undefined,
    { maximumFractionDigits: 2 }
  );
}

function fixed(value, digits = 2) {
  return Number.isFinite(value)
    ? value.toFixed(digits)
    : "—";
}

// ================================================
// 3. API CLIENT
// ================================================

async function api(path, options = {}) {
  const base =
    import.meta.env.VITE_API_BASE || "";

  const response = await fetch(
    `${base}/api${path}`,
    {
      cache: "no-store",
      ...options
    }
  );

  let data;

  try {
    data = await response.json();
  } catch {
    throw new Error(
      "Backend did not return JSON. Check FastAPI."
    );
  }

  if (!response.ok) {
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : Array.isArray(data.detail)
          ? data.detail.map(
              item =>
                `${item.loc?.at(-1)}: ${item.msg}`
            ).join("; ")
          : `Request failed (HTTP ${response.status})`
    );
  }

  return data;
}


// ================================================
// 4. SHARED DASHBOARD COMPONENTS
// ================================================

function Panel({
  title,
  sub,
  action,
  children,
  className = ""
}) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-head">
        <div>
          <h2>{title}</h2>
          {sub && <p>{sub}</p>}
        </div>
        {action}
      </div>

      {children}
    </section>
  );
}


function Notice({ children }) {
  return (
    <div className="notice">
      <Info size={19} />
      <div>{children}</div>
    </div>
  );
}


function ErrorMessage({ message }) {
  if (!message) return null;

  return (
    <div className="error" role="alert">
      <AlertCircle size={19} />
      <span>{message}</span>
    </div>
  );
}


function Empty({ children }) {
  return (
    <div className="empty">
      <Activity size={29} />
      <div>{children}</div>
    </div>
  );
}


function DetailRows({ rows }) {
  return rows.map(([label, value]) => (
    <div className="context-row" key={label}>
      <span>{label}</span>
      <strong>{value ?? "—"}</strong>
    </div>
  ));
}


function Metrics({ items }) {
  return (
    <div className="metric-grid">
      {items.map(([label, value, description]) => (
        <div className="panel metric" key={label}>
          <span>{label}</span>
          <strong>{value}</strong>
          <small>{description}</small>
        </div>
      ))}
    </div>
  );
}


function RefreshButton({
  busy,
  onClick,
  label = "Refresh"
}) {
  return (
    <button
      type="button"
      className="secondary"
      disabled={busy}
      onClick={onClick}
    >
      <RefreshCw
        size={15}
        className={busy ? "spin" : ""}
      />

      {busy ? "Refreshing…" : label}
    </button>
  );
}


function CitySelect({
  value,
  onChange,
  disabled = false
}) {
  return (
    <select
      className="geo-select"
      value={value}
      disabled={disabled}
      onChange={event =>
        onChange(event.target.value)
      }
    >
      {trainedCities.map(city => (
        <option key={city} value={city}>
          {city}
        </option>
      ))}
    </select>
  );
}


// ================================================
// 5. AQI GAUGE
// ================================================

function GaugeView({
  value,
  label = "AQI proxy"
}) {
  const safeValue = Math.max(
    0,
    Math.min(500, Number(value))
  );

  return (
    <div className="gauge">

      <svg
        viewBox="0 0 220 132"
        role="img"
        aria-label={`${label}: ${value} out of 500`}
      >

        <path
          d="M20 112 A90 90 0 0 1 200 112"
          fill="none"
          stroke="var(--track)"
          strokeWidth="15"
          strokeLinecap="round"
        />

        <path
          d="M20 112 A90 90 0 0 1 200 112"
          pathLength="100"
          fill="none"
          stroke={colorFor(safeValue)}
          strokeWidth="15"
          strokeLinecap="round"
          strokeDasharray={`${safeValue / 5} 100`}
        />

        <text
          x="110"
          y="91"
          textAnchor="middle"
          fontSize="48"
          fontWeight="750"
          fill="var(--ink)"
        >
          {nfmt(value)}
        </text>

        <text
          x="110"
          y="112"
          textAnchor="middle"
          fontSize="11"
          fill="var(--muted)"
        >
          {label} / 500
        </text>

      </svg>

    </div>
  );
}


function Category({ value, name }) {
  return (
    <span
      className="category"
      style={{
        background: colorFor(value) + "22"
      }}
    >
      <i style={{ background: colorFor(value) }} />
      {name}
    </span>
  );
}


function AQIScale() {
  return (
    <>
      <div className="scale">
        {bands.map(([name, limit, color], index) => (
          <div
            key={name}
            title={`${name}: up to ${limit}`}
            style={{
              background: color,
              flex: index < 2 ? 1 : 2
            }}
          />
        ))}
      </div>

      <div className="scale-label">
        <span>0 · Good</span>
        <span>500 · Severe</span>
      </div>
    </>
  );
}


// ================================================
// 6. ENVIRONMENTAL MEASUREMENTS
// ================================================

function Pollutants({
  measurements,
  all = false
}) {
  if (!measurements) return null;

  const visible = all
    ? fields
    : fields.slice(0, 6);

  return (
    <div className="pollutants">
      {visible.map(([key, label, unit]) => (
        <div className="pollutant" key={key}>
          <span>{label}</span>
          <strong>{nfmt(measurements[key])}</strong>
          <small>{unit}</small>
        </div>
      ))}
    </div>
  );
}


// ================================================
// 7. FORECAST AND WEATHER CARDS
// ================================================

function ForecastCard({ result }) {
  const inputAge = result
    ? (
        Date.now()
        - new Date(result.observed_at).getTime()
      ) / 3600000
    : Infinity;

  const fresh = result
    && Number.isFinite(inputAge)
    && inputAge >= 0
    && inputAge <= 6
    && new Date(result.target_at).getTime()
      > Date.now();

  return (
    <Panel
      title="24-hour AQI forecast"
      sub="Residual XGBoost · 75 features"
      className="forecast"
    >
      {result ? (
        <>
          {!fresh && (
            <p className="small-note">
              Saved forecast is no longer fresh.
              Refresh to retrieve newer inputs.
            </p>
          )}

          <GaugeView value={result.predicted_aqi} />

          <Category
            value={result.predicted_aqi}
            name={result.category}
          />

          <div className="target">
            <Clock3 size={15} />
            Target: {stamp(result.target_at)}
          </div>

          <AQIScale />

          <DetailRows
            rows={[
              [
                "Current AQI proxy",
                nfmt(result.current_aqi)
              ],
              [
                "Estimated change",
                (
                  result.predicted_change > 0
                    ? "+"
                    : ""
                ) + nfmt(result.predicted_change)
              ]
            ]}
          />
        </>
      ) : (
        <Empty>
          Advanced forecast unavailable.
          No synthetic fallback is displayed.
        </Empty>
      )}
    </Panel>
  );
}


function WeatherCard({ observation }) {
  const m = observation?.measurements;

  return (
    <Panel
      title="Current weather"
      sub={observation?.weather}
    >
      {m ? (
        <>
          <div className="weather-main">
            <CloudSun size={54} />

            <div>
              <strong>{nfmt(m.temperature)}°</strong>
              <span>Celsius</span>
            </div>
          </div>

          <div className="weather-grid">

            {[
              [
                Droplets,
                "Humidity",
                `${nfmt(m.humidity)}%`
              ],
              [
                Wind,
                "Wind speed",
                `${nfmt(m.wind_speed)} m/s`
              ],
              [
                Gauge,
                "Pressure",
                `${nfmt(m.pressure)} hPa`
              ],
              [
                Activity,
                "Provider AQI",
                observation.provider_aqi
                  ? `${observation.provider_aqi} / 5`
                  : "Not available"
              ]
            ].map(([Icon, label, value]) => (
              <div key={label}>
                <Icon size={18} />
                <span>{label}</span>
                <strong>{value}</strong>
              </div>
            ))}

          </div>

          <p className="small-note">
            {observation.source === "demo"
              ? "Simulated conditions."
              : "OpenWeather data. Provider AQI uses a separate 1–5 scale."}
          </p>

        </>
      ) : (
        <Empty>Current weather unavailable.</Empty>
      )}
    </Panel>
  );
}


// ================================================
// 8. FORECAST HISTORY CHART
// ================================================

function ForecastTrend({
  records,
  version,
  city
}) {
  const selectedVersion =
    version || records[0]?.model_version;

  const data = records
    .filter(
      row =>
        row.model_version === selectedVersion
    )
    .map(row => ({
      time: new Date(row.target_at).getTime(),
      predicted: row.predicted_aqi
    }))
    .filter(row => Number.isFinite(row.time))
    .sort((a, b) => a.time - b.time);

  return (
    <Panel
      title="Advanced forecast trend"
      sub={`${city || "Selected city"} · saved forecasts from one model version`}
      className="trend"
    >

      {data.length > 1 ? (
        <ResponsiveContainer
          width="100%"
          height={270}
        >
          <AreaChart data={data}>

            <CartesianGrid
              stroke="var(--line)"
              vertical={false}
            />

            <XAxis
              dataKey="time"
              type="number"
              scale="time"
              domain={["dataMin", "dataMax"]}
              tickFormatter={value => stamp(value)}
              tick={{ fontSize: 11 }}
              minTickGap={25}
            />

            <YAxis
              domain={[0, 500]}
              tick={{ fontSize: 11 }}
            />

            <Tooltip
              labelFormatter={value => stamp(value)}
            />

            <Area
              type="linear"
              dataKey="predicted"
              name="Predicted AQI proxy"
              stroke="var(--chart-line)"
              strokeWidth={2.5}
              fill="var(--chart-fill)"
              dot={{ r: 3 }}
            />

          </AreaChart>
        </ResponsiveContainer>
      ) : (
        <Empty>
          More distinct hourly forecasts are required
          to display a trend.
        </Empty>
      )}

      {data.length > 0 && <details className="chart-data">
        <summary>View forecast values as a table</summary>
        <div className="table-wrap" role="region" aria-label="Forecast values" tabIndex={0}>
          <table><thead><tr><th scope="col">Target time</th><th scope="col">Predicted AQI proxy</th></tr></thead>
            <tbody>{data.map((point, index) => <tr key={`${point.time}-${index}`}><td>{stamp(point.time)}</td><td>{nfmt(point.predicted)}</td></tr>)}</tbody>
          </table>
        </div>
      </details>}
      <p className="small-note">
        Stored predictions at their target times,
        not measured historical AQI. Lines connect
        saved records and do not represent additional
        hourly observations.
      </p>

    </Panel>
  );
}


// ================================================
// 9. OVERVIEW PAGE
// ================================================

function Overview({ mode, navigate }) {
  const [initialCity] = useState(() => {
    const saved = readPreference(browserStorage(), CITY_KEY, trainedCities, "Hyderabad");
    return mode === "live" ? `${saved},IN` : saved;
  });
  const activeRequest = useRef(null);

  const [city, setCity] = useState(initialCity);
  const [activeCity, setActiveCity] =
    useState(canonicalCity(initialCity) || "Hyderabad");

  const [observation, setObservation] =
    useState(null);

  const [forecast, setForecast] =
    useState(null);

  const [records, setRecords] =
    useState([]);

  const [busy, setBusy] =
    useState(true);

  const [errors, setErrors] =
    useState([]);

  const [supported, setSupported] =
    useState(mode === "live");


  async function refresh(value = city) {
    if (!value.trim() || activeRequest.current) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    const signal = controller.signal;

    setBusy(true);
    setErrors([]);
    setObservation(null);
    setForecast(null);
    setRecords([]);

    const canonical = canonicalCity(value);
    if (canonical) writePreference(browserStorage(), CITY_KEY, canonical, trainedCities);

    const location =
      canonical && mode === "live"
        ? `${canonical},IN`
        : canonical || value.trim();

    const canForecast =
      mode === "live" && Boolean(canonical);

    setSupported(canForecast);
    setActiveCity(canonical || value.trim());

    const messages = [];

    try {
      const jobs = [
        api(
          "/observations?city="
          + encodeURIComponent(location), { signal }
        )
      ];

      if (canForecast) {
        jobs.push(
          api(
            "/temporal/run?city="
            + encodeURIComponent(canonical),
            { method: "POST", signal }
          )
        );
      }

      const results =
        await Promise.allSettled(jobs);
      if (signal.aborted) return;

      if (results[0].status === "fulfilled") {
        setObservation(results[0].value);
      } else {
        messages.push(
          "Current observations: "
          + results[0].reason.message
        );
      }

      if (canForecast) {
        if (results[1].status === "fulfilled") {
          setForecast(results[1].value);
        } else {
          messages.push(
            "Advanced forecast: "
            + results[1].reason.message
          );
        }

        try {
          const history = await api(
            "/temporal/history?city="
            + encodeURIComponent(canonical), { signal }
          );

          if (!signal.aborted) setRecords(history.items || []);

        } catch (error) {
          messages.push(
            "Forecast history: " + error.message
          );
        }
      }

    } catch (error) {
      messages.push(error.message);

    } finally {
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        if (!signal.aborted) {
          setErrors(messages);
          setBusy(false);
        }
      }
    }
  }

  useEffect(() => {
    refresh(initialCity);
    return () => {
      activeRequest.current?.abort();
      activeRequest.current = null;
    };
  }, []);


  return (
    <>

      <form
        className="search"
        style={{ marginBottom: 18 }}
        onSubmit={event => {
          event.preventDefault();
          refresh();
        }}
      >
        <MapPin size={18} />

        <input
          value={city}
          disabled={busy}
          onChange={event =>
            setCity(event.target.value)
          }
          list="overview-cities"
          placeholder="Search a city, e.g. Hyderabad,IN"
          maxLength={100}
          autoComplete="off"
          aria-label="Search city"
          required
        />

        <datalist id="overview-cities">
          {trainedCities.map(name => (
            <option
              key={name}
              value={
                mode === "live"
                  ? name + ",IN"
                  : name
              }
            />
          ))}
        </datalist>

        <button disabled={busy} aria-label="Search city">
          <Search size={19} aria-hidden="true" /> <span>Search</span>
        </button>
      </form>
      <div className="quick-cities" role="group" aria-label="Supported forecast cities">
        <span>Forecast cities</span>
        {trainedCities.map(name => <button type="button" key={name} className="city-chip"
          aria-pressed={activeCity === name} disabled={busy}
          onClick={() => {
            const next = mode === "live" ? `${name},IN` : name;
            setCity(next);
            refresh(next);
          }}>{name}</button>)}
      </div>


      <Notice>
        <strong>
          Historical provider-data forecasting.
        </strong>

        {" "}Forecasts estimate an experimental
        AQI proxy, not official CPCB AQI.
        Current readings and forecast inputs
        may have different timestamps.
      </Notice>

      {!supported && (
        <Notice>
          {mode !== "live"
            ? "Live data mode is required for advanced forecasting."
            : "Current monitoring is available beyond the trained cities, but advanced forecasting supports only six Indian cities."}
        </Notice>
      )}

      {errors.map((message, index) => (
        <ErrorMessage
          key={index}
          message={message}
        />
      ))}

      {observation?.cache_status === "stale-cache" && (
        <Notice>
          Provider temporarily unavailable. Showing previously retrieved readings
          (cached {Math.ceil(observation.cache_age_seconds / 60)} minutes ago).
          These are not newly collected measurements.
        </Notice>
      )}

      <div className="location-bar">
        <div>
          <MapPin size={17} />

          <strong>
            {observation?.city || activeCity}
          </strong>

          {observation && (
            <span>
              Observed {stamp(observation.observed_at)}
              {observation.cache_status === "fresh-cache" && " · Cached"}
              {observation.cache_status === "stale-cache" && " · Stale"}
            </span>
          )}
        </div>

        <div className="location-actions">
          <ObservationStatus observation={observation} />
          <RefreshButton busy={busy} onClick={() => {
            const selected = canonicalCity(activeCity);
            const value = selected && mode === "live" ? `${selected},IN` : activeCity;
            setCity(value);
            refresh(value);
          }} />
        </div>
      </div>

      {busy && !observation && !forecast ? (
        <LoadingCards label="Collecting environmental conditions and latest forecast…" />
      ) : (
        <>
          <div className="hero-grid">

            <ForecastCard result={forecast} />

            <WeatherCard observation={observation} />

            <Panel
              title="Forecast intelligence"
              sub="Advanced machine learning"
            >

              <div className="context-icon">
                <BrainCircuit size={34} />
              </div>

              <h3>Residual XGBoost</h3>

              <p>
                Historical pollution and weather
                patterns estimate the change in AQI
                over the next 24 hours.
              </p>

              <DetailRows
                rows={[
                  ["Input features", 75],
                  ["Forecast horizon", "24 hours"],
                  [
                    "Test MAE",
                    fixed(forecast?.metrics?.mae)
                  ],
                  [
                    "Input timestamp",
                    stamp(forecast?.observed_at)
                  ],
                  [
                    "Forecast storage",
                    forecast
                      ? forecast.reused
                        ? "Existing record"
                        : "Saved"
                      : "—"
                  ]
                ]}
              />

              <button
                className="text-button"
                onClick={() =>
                  navigate("Model insights")
                }
              >
                View model evaluation
                <ArrowUpRight size={15} />
              </button>

              <button
                className="text-button"
                onClick={() =>
                  navigate("Pollution map")
                }
              >
                Explore pollution map
                <ArrowUpRight size={15} />
              </button>

            </Panel>
          </div>

          {observation && (
            <>
              <div className="section-heading">
                <h2>Pollutant measurements</h2>

                <span>
                  {observation.source === "demo"
                    ? "Simulated readings"
                    : "OpenWeather · µg/m³"}
                </span>
              </div>

              <Pollutants
                measurements={
                  observation.measurements
                }
              />
            </>
          )}

          {supported && (
            <ForecastTrend
              records={records}
              version={forecast?.model_version}
              city={activeCity}
            />
          )}

        </>
      )}
    </>
  );
}


// ================================================
// 10. TEMPORAL FORECAST PAGE
// ================================================

function TemporalPage({ mode }) {
  const publicAccess = usePublicAccess();
  const [city, setCity] =
    useState("Hyderabad");

  const [result, setResult] =
    useState(null);

  const [records, setRecords] =
    useState([]);

  const [busy, setBusy] =
    useState(false);

  const [error, setError] =
    useState("");


  async function generate(event) {
    event.preventDefault();

    setBusy(true);
    setError("");
    setResult(null);
    setRecords([]);

    try {
      const data = await api(
        "/temporal/run?city="
        + encodeURIComponent(city),
        { method: "POST" }
      );

      setResult(data);

      const history = await api(
        "/temporal/history?city="
        + encodeURIComponent(city)
      );

      setRecords(history.items || []);

    } catch (err) {
      setError(err.message);

    } finally {
      setBusy(false);
    }
  }


  return (
    <>
      <Notice>
        <strong>
          Advanced historical-data model.
        </strong>

        {" "}Forecasts estimate a provider-derived
        AQI proxy. Independent station-based
        validation is still required.
      </Notice>

      <ErrorMessage message={error} />

      <Panel
        title={publicAccess ? "Latest scheduled temporal forecast" : "Generate temporal forecast"}
        sub="Residual XGBoost · 75 engineered features"
      >

        <form onSubmit={generate}>

          <label className="field">
            Select a trained city

            <CitySelect
              value={city}
              disabled={busy}
              onChange={value => {
                setCity(value);
                setResult(null);
                setRecords([]);
                setError("");
              }}
            />
          </label>

          <button
            className="primary"
            disabled={busy || mode !== "live"}
          >
            <RefreshCw
              size={17}
              className={busy ? "spin" : ""}
            />

            {busy
              ? "Loading forecast…"
              : publicAccess ? "Load latest 24-hour forecast" : "Generate and save 24-hour forecast"}
          </button>

          {mode !== "live" && (
            <p className="small-note">
              Live data mode is required.
            </p>
          )}

        </form>

      </Panel>

      {busy && <LoadingCards label="Loading the latest forecast…" count={2} />}
      {result && (
        <>

          <div className="notice notice-success" style={{ marginTop: 18 }}>
            <CheckCircle size={19} />

            <div>
              {publicAccess ? "Saved forecast retrieved." : result.reused
                ? "Existing hourly forecast reused."
                : "Advanced forecast saved to PostgreSQL."}

              {" "}Record ID: {result.id}
            </div>
          </div>

          <div className="two-grid">

            <ForecastCard result={result} />

            <Panel
              title="Forecast details"
              sub="Advanced temporal inference"
            >
              <DetailRows
                rows={[
                  ["City", result.city],
                  ["Algorithm", result.algorithm],
                  ["Features", result.feature_count],
                  [
                    "Input timestamp",
                    stamp(result.observed_at)
                  ],
                  [
                    "Target timestamp",
                    stamp(result.target_at)
                  ],
                  [
                    "Input age at generation",
                    `${result.input_age_hours} hours`
                  ],
                  [
                    "Saved at",
                    stamp(result.created_at)
                  ],
                  [
                    "Model version",
                    result.model_version?.slice(0, 12)
                  ]
                ]}
              />
            </Panel>

          </div>

          <div style={{ marginTop: 18 }}>
            <Metrics
              items={[
                [
                  "MAE",
                  fixed(result.metrics.mae),
                  "Historical test error"
                ],
                [
                  "RMSE",
                  fixed(result.metrics.rmse),
                  "Historical test RMSE"
                ],
                [
                  "R²",
                  fixed(result.metrics.r2, 3),
                  "Explained test variance"
                ],
                [
                  "Improvement",
                  fixed(result.improvement_percent) + "%",
                  "Over persistence"
                ]
              ]}
            />
          </div>

          <div className="section-heading">
            <h2>Recent environmental inputs</h2>
            <span>{stamp(result.observed_at)}</span>
          </div>

          <Pollutants
            measurements={result.measurements}
            all
          />

          <ForecastTrend
            city={result.city}
            records={records}
            version={result.model_version}
          />

          <p className="small-note">
            {result.note}
          </p>

        </>
      )}

    </>
  );
}


// ================================================
// 11. MANUAL PREDICTION PAGE
// ================================================

function ManualPage() {
  const [city, setCity] =
    useState("Hyderabad");

  const [values, setValues] = useState(
    Object.fromEntries(
      fields.map(
        ([key, , , value]) => [
          key,
          String(value)
        ]
      )
    )
  );

  const [model, setModel] =
    useState(null);

  const [result, setResult] =
    useState(null);

  const [busy, setBusy] =
    useState(false);

  const [error, setError] =
    useState("");


  useEffect(() => {
    api("/model")
      .then(setModel)
      .catch(err => setError(err.message));
  }, []);


  async function predict(event) {
    event.preventDefault();

    setBusy(true);
    setError("");
    setResult(null);

    try {
      const measurements =
        Object.fromEntries(
          Object.entries(values).map(
            ([key, value]) => [
              key,
              Number(value)
            ]
          )
        );

      const data = await api(
        "/predict",
        {
          method: "POST",

          headers: {
            "Content-Type": "application/json"
          },

          body: JSON.stringify({
            city,
            measurements
          })
        }
      );

      setResult(data);

    } catch (err) {
      setError(err.message);

    } finally {
      setBusy(false);
    }
  }


  return (
    <>

      <Notice>
        <strong>
          Experimental manual prediction.
        </strong>

        {" "}This page uses the original ten-input
        model, not the advanced temporal model.

        {" "}Training source: {
          model?.training_source || "Loading…"
        }.
      </Notice>

      <ErrorMessage message={error} />

      <div className="two-grid">

        <Panel
          title="Environmental inputs"
          sub="Enter your environmental scenario"
        >

          <form onSubmit={predict}>

            <label className="field">
              Location label

              <input
                required
                maxLength={100}
                value={city}
                disabled={busy}
                onChange={event =>
                  setCity(event.target.value)
                }
              />
            </label>

            <div className="form-grid">

              {fields.map(([key, label, unit]) => (
                <label
                  className="field"
                  key={key}
                >

                  {label} <span>({unit})</span>

                  <input
                    type="number"
                    required
                    step="any"
                    disabled={busy}
                    min={
                      key === "temperature"
                        ? -90
                        : key === "pressure"
                          ? 300
                          : 0
                    }
                    max={
                      key === "humidity"
                        ? 100
                        : key === "temperature"
                          ? 65
                          : key === "pressure"
                            ? 1150
                            : key === "wind_speed"
                              ? 120
                              : undefined
                    }
                    value={values[key]}
                    onChange={event =>
                      setValues(previous => ({
                        ...previous,
                        [key]: event.target.value
                      }))
                    }
                  />

                </label>
              ))}

            </div>

            <button
              className="primary"
              disabled={busy}
            >
              <FlaskConical size={17} />

              {busy
                ? "Predicting…"
                : "Generate experimental prediction"}
            </button>

          </form>

        </Panel>


        <Panel
          title="Manual prediction result"
          sub="Original ten-input model"
        >

          {result ? (
            <>

              <GaugeView
                value={result.aqi}
                label="Experimental AQI"
              />

              <Category
                value={result.aqi}
                name={result.category}
              />

              <DetailRows
                rows={[
                  ["City", result.city],
                  [
                    "Target time",
                    stamp(result.target_at)
                  ],
                  [
                    "Training source",
                    result.model_source
                  ],
                  [
                    "Storage",
                    result.persisted === false ? "Not saved to prediction history" : "Saved to original history"
                  ]
                ]}
              />

            </>
          ) : busy ? (
            <LoadingCards label="Running the experimental prediction…" count={1} />
          ) : (
            <Empty>
              Submit the form to generate
              an experimental prediction.
            </Empty>
          )}

        </Panel>

      </div>

    </>
  );
}


// ================================================
// 12. UNIFIED HISTORY PAGE
// ================================================

function HistoryPage() {
  const publicAccess = usePublicAccess();
  const [advanced, setAdvanced] =
    useState([]);

  const [legacy, setLegacy] =
    useState([]);

  const [filter, setFilter] =
    useState("All cities");

  const [busy, setBusy] =
    useState(false);

  const [error, setError] =
    useState("");


  async function load(city = filter) {
    setBusy(true);
    setError("");

    const suffix = city === "All cities"
      ? ""
      : "&city=" + encodeURIComponent(city);

    try {
      const results = await Promise.allSettled([
        api(
          "/temporal/history?limit=200"
          + suffix
        ),
        publicAccess ? Promise.resolve({items: []}) : api("/history?limit=200")
      ]);

      const messages = [];

      if (results[0].status === "fulfilled") {
        setAdvanced(
          results[0].value.items || []
        );
      } else {
        setAdvanced([]);
        messages.push(results[0].reason.message);
      }

      if (results[1].status === "fulfilled") {
        setLegacy(
          results[1].value.items || []
        );
      } else {
        setLegacy([]);
        messages.push(results[1].reason.message);
      }

      setError(messages.join("; "));

    } finally {
      setBusy(false);
    }
  }


  useEffect(() => {
    load();
  }, []);


  return (
    <>

      <ErrorMessage message={error} />

      <Panel
        title="Advanced temporal forecasts"
        sub="Latest 200 records · duplicate protection enabled"
        action={
          <RefreshButton
            busy={busy}
            onClick={() => load()}
          />
        }
      >

        <label className="field">
          Filter advanced forecasts by city

          <select
            className="geo-select"
            value={filter}
            disabled={busy}
            onChange={event => {
              setFilter(event.target.value);
              load(event.target.value);
            }}
          >

            <option>All cities</option>

            {trainedCities.map(city => (
              <option key={city}>
                {city}
              </option>
            ))}

          </select>
        </label>

        <div className="table-wrap" role="region" aria-label="Advanced forecast history" tabIndex={0}>
          <table>

            <thead>
              <tr>
                {[
                  "City",
                  "Observed",
                  "Target time",
                  "Current AQI proxy",
                  "Forecast",
                  "Category",
                  "Model version"
                ].map(label => (
                  <th key={label}>{label}</th>
                ))}
              </tr>
            </thead>

            <tbody>
              {advanced.map(record => (
                <tr key={record.id}>

                  <td>{record.city}</td>

                  <td>
                    {stamp(record.observed_at)}
                  </td>

                  <td>
                    {stamp(record.target_at)}
                  </td>

                  <td>
                    {nfmt(record.current_aqi)}
                  </td>

                  <td className="font-bold">
                    {record.predicted_aqi}
                  </td>

                  <td>
                    <span
                      className="pill"
                      style={{
                        background:
                          colorFor(record.predicted_aqi)
                          + "22"
                      }}
                    >
                      {record.category}
                    </span>
                  </td>

                  <td>
                    {record.model_version?.slice(0, 12)}
                  </td>

                </tr>
              ))}
            </tbody>

          </table>

          {!advanced.length && (
            <Empty>
              {busy
                ? "Loading records…"
                : "No advanced forecasts for this selection."}
            </Empty>
          )}

        </div>

      </Panel>


      {!publicAccess && <div style={{ marginTop: 20 }}>

        <Panel
          title="Original and manual predictions"
          sub="Previous experimental records · all cities"
        >

          <div className="table-wrap" role="region" aria-label="Manual prediction history" tabIndex={0}>

            <table>

              <thead>
                <tr>
                  {[
                    "City",
                    "Generated",
                    "Target time",
                    "Predicted AQI",
                    "Category",
                    "Input source",
                    "Training source"
                  ].map(label => (
                    <th key={label}>{label}</th>
                  ))}
                </tr>
              </thead>

              <tbody>

                {legacy.slice().reverse().map(record => (
                  <tr key={record.id}>

                    <td>{record.city}</td>

                    <td>
                      {stamp(record.created_at)}
                    </td>

                    <td>
                      {stamp(record.target_at)}
                    </td>

                    <td className="font-bold">
                      {record.aqi}
                    </td>

                    <td>
                      <span
                        className="pill"
                        style={{
                          background:
                            colorFor(record.aqi) + "22"
                        }}
                      >
                        {record.category}
                      </span>
                    </td>

                    <td>{record.source}</td>

                    <td>{record.model_source}</td>

                  </tr>
                ))}

              </tbody>

            </table>

            {!legacy.length && (
              <Empty>
                <Database size={25} />
                No previous prediction records.
              </Empty>
            )}

          </div>

        </Panel>

      </div>}

    </>
  );
}


// ================================================
// 13. ADVANCED MODEL INSIGHTS
// ================================================

function InsightsPage() {
  const [report, setReport] =
    useState(null);

  const [error, setError] =
    useState("");

  const [busy, setBusy] =
    useState(false);


  async function load() {
    setBusy(true);
    setError("");

    try {
      setReport(
        await api("/temporal/model")
      );

    } catch (err) {
      setError(err.message);

    } finally {
      setBusy(false);
    }
  }


  useEffect(() => {
    load();
  }, []);


  if (!report) {
    return (
      <>
        <ErrorMessage message={error} />

        <Panel title="Advanced model information">

          <Empty>
            {busy
              ? "Loading model evaluation…"
              : "Model evaluation unavailable."}
          </Empty>

          <RefreshButton
            busy={busy}
            onClick={load}
          />

        </Panel>
      </>
    );
  }

  const metrics = report.model_metrics;
  const baseline = report.persistence_metrics;

  const importance = Object.entries(
    report.feature_importance || {}
  )
    .map(([name, value]) => ({
      name,
      importance: value * 100
    }))
    .sort(
      (a, b) => b.importance - a.importance
    )
    .slice(0, 15);

  const comparisons = [
    {
      name: "Persistence",
      mae: baseline.mae,
      rmse: baseline.rmse
    },
    {
      name: "Residual XGBoost",
      mae: metrics.mae,
      rmse: metrics.rmse
    }
  ];

  const validation = Object.entries(
    report.validation_results || {}
  )
    .map(([weight, values]) => ({
      weight,
      mae: values.mae
    }))
    .sort(
      (a, b) => Number(a.weight) - Number(b.weight)
    );

  const cityMetrics = Object.entries(
    report.city_metrics || {}
  ).map(([city, values]) => ({
    city,
    model: values.model.mae,
    persistence: values.persistence.mae,
    rows: values.rows
  }));


  return (
    <>

      <Notice>
        <strong>
          Advanced historical model evaluation.
        </strong>

        {" "}Historical test results do not
        establish official station-based accuracy
        or guarantee future performance.
      </Notice>

      <ErrorMessage message={error} />

      <Metrics
        items={[
          [
            "Model MAE",
            fixed(metrics.mae),
            "Mean absolute error"
          ],
          [
            "Model RMSE",
            fixed(metrics.rmse),
            "Root mean squared error"
          ],
          [
            "R² Score",
            fixed(metrics.r2, 3),
            "Explained test variance"
          ],
          [
            "MAE improvement",
            fixed(report.mae_improvement_percent)
            + "%",
            "Over persistence baseline"
          ]
        ]}
      />


      <div className="two-grid">

        <Panel
          title="Model feature importance"
          sub="Top 15 of 75 engineered features"
        >

          <ResponsiveContainer
            width="100%"
            height={420}
          >

            <BarChart
              layout="vertical"
              data={importance}
              margin={{ right: 15 }}
            >

              <CartesianGrid
                horizontal={false}
                stroke="var(--line)"
              />

              <XAxis
                type="number"
                unit="%"
                tick={{ fontSize: 11 }}
              />

              <YAxis
                type="category"
                dataKey="name"
                width={130}
                tick={{ fontSize: 10 }}
              />

              <Tooltip
                formatter={value =>
                  fixed(value) + "%"
                }
              />

              <Bar
                dataKey="importance"
                name="Feature importance"
                fill="#15998a"
                radius={[0, 5, 5, 0]}
              />

            </BarChart>

          </ResponsiveContainer>

          <p className="small-note">
            Feature importance describes model
            associations, not causal effects.
          </p>

        </Panel>


        <Panel
          title="Training information"
          sub="Advanced temporal learning"
        >

          <DetailRows
            rows={[
              ["Algorithm", report.algorithm],
              ["Features", report.feature_count],
              [
                "Training rows",
                nfmt(report.training_rows)
              ],
              [
                "Validation rows",
                nfmt(report.validation_rows)
              ],
              [
                "Testing rows",
                nfmt(report.test_rows)
              ],
              [
                "Forecast horizon",
                `${report.forecast_horizon} hours`
              ],
              ["Blend weight", report.blend_weight],
              [
                "Persistence MAE",
                fixed(baseline.mae)
              ],
              [
                "Beats persistence",
                report.beats_persistence
                  ? "Yes"
                  : "No"
              ],
              [
                "Test period start",
                new Date(
                  report.test_period.start
                ).toLocaleString()
              ],
              [
                "Test period end",
                new Date(
                  report.test_period.end
                ).toLocaleString()
              ]
            ]}
          />

          <p className="small-note">
            {report.target_description}
          </p>

        </Panel>

      </div>


      <div
        className="two-grid"
        style={{ marginTop: 18 }}
      >

        <Panel
          title="Baseline model comparison"
          sub="Lower MAE and RMSE are better"
        >

          <ResponsiveContainer
            width="100%"
            height={270}
          >

            <BarChart data={comparisons}>

              <CartesianGrid strokeDasharray="3 3" />

              <XAxis
                dataKey="name"
                tick={{ fontSize: 11 }}
              />

              <YAxis />
              <Tooltip />
              <Legend />

              <Bar
                dataKey="mae"
                name="MAE"
                fill="#39877c"
              />

              <Bar
                dataKey="rmse"
                name="RMSE"
                fill="#94a3b8"
              />

            </BarChart>

          </ResponsiveContainer>

        </Panel>


        <Panel
          title="Validation blend selection"
          sub="Residual weighting · lower MAE is better"
        >

          <ResponsiveContainer
            width="100%"
            height={270}
          >

            <AreaChart data={validation}>

              <CartesianGrid strokeDasharray="3 3" />

              <XAxis dataKey="weight" />

              <YAxis />

              <Tooltip />

              <Area
                type="linear"
                dataKey="mae"
                name="Validation MAE"
                stroke="var(--chart-line)"
                fill="var(--chart-fill)"
                strokeWidth={2}
              />

            </AreaChart>

          </ResponsiveContainer>

        </Panel>

      </div>


      <div style={{ marginTop: 18 }}>

        <Panel
          title="City-wise model performance"
          sub="Historical test MAE by city"
        >

          <ResponsiveContainer
            width="100%"
            height={300}
          >

            <BarChart data={cityMetrics}>

              <CartesianGrid strokeDasharray="3 3" />

              <XAxis
                dataKey="city"
                tick={{ fontSize: 11 }}
              />

              <YAxis />
              <Tooltip />
              <Legend />

              <Bar
                dataKey="model"
                name="Residual XGBoost"
                fill="#39877c"
                radius={[4, 4, 0, 0]}
              />

              <Bar
                dataKey="persistence"
                name="Persistence"
                fill="#94a3b8"
                radius={[4, 4, 0, 0]}
              />

            </BarChart>

          </ResponsiveContainer>

          <div className="table-wrap" role="region" aria-label="Model evaluation results" tabIndex={0}>

            <table>

              <thead>
                <tr>
                  <th>City</th>
                  <th>Model MAE</th>
                  <th>Baseline MAE</th>
                  <th>Test rows</th>
                  <th>Better method</th>
                </tr>
              </thead>

              <tbody>

                {cityMetrics.map(row => (
                  <tr key={row.city}>

                    <td>{row.city}</td>

                    <td>{fixed(row.model)}</td>

                    <td>{fixed(row.persistence)}</td>

                    <td>{nfmt(row.rows)}</td>

                    <td>
                      {row.model < row.persistence
                        ? "Residual XGBoost"
                        : row.model === row.persistence
                          ? "Tie"
                          : "Persistence"}
                    </td>

                  </tr>
                ))}

              </tbody>

            </table>

          </div>

        </Panel>

      </div>

    </>
  );
}


// ================================================
// 14. MAIN APPLICATION
// ================================================

function WorkspaceNav({ tab, navigate }) {
  return <nav aria-label="Workspace navigation" className="observatory-nav">
    {nav.map(({group,pages}) => <div className="nav-group" key={group}><div className="nav-group-label">{group}</div>{pages.map(([name, Icon, label]) => <button type="button" key={name} onClick={() => navigate(name)}
      className={tab === name ? "nav active" : "nav"} aria-label={label} title={label} aria-current={tab === name ? "page" : undefined}>
      <Icon size={17} aria-hidden="true" /><span>{label}</span>
    </button>)}</div>)}
  </nav>;
}

function App({ theme }) {
  const publicAccess = usePublicAccess();
  const [tab, setTab] =
    useState("Nationwide AQI");

  const [menu, setMenu] = useState(false);
  const menuButton = useRef(null);
  const heading = useRef(null);
  const focusNext = useRef(false);

  const [mode, setMode] =
    useState("");

  const [error, setError] =
    useState("");

  const [connecting, setConnecting] =
    useState(false);


  async function initialize() {
    setConnecting(true);
    setError("");

    try {
      const data = await api("/cities");

      setMode(data.mode);

    } catch (err) {
      setError(err.message);

    } finally {
      setConnecting(false);
    }
  }


  useEffect(() => {
    initialize();
  }, []);


  useEffect(() => {
    if (focusNext.current) {
      heading.current?.focus({ preventScroll: true });
      focusNext.current = false;
    }
  }, [tab]);

  function navigate(page) {
    focusNext.current = page !== tab;
    setTab(page);
    setMenu(false);

    window.scrollTo(0, 0);

    if (page === tab) heading.current?.focus({ preventScroll: true });
  }


  return (
    <div className={publicAccess ? "shell atlas-shell atlas-public" : "shell atlas-shell"}>
      <a className="skip-link" href="#workspace-content">Skip to main content</a>
      {/* SIDEBAR */}

      <aside className="sidebar">

        <div className="brand">

          <div className="brand-icon">
            <Wind size={27} />
          </div>

          <div>
            AirSense
            <span>Air quality observatory</span>
          </div>

        </div>


        <WorkspaceNav tab={tab} navigate={navigate} />


        <div className="side-bottom">

          <SessionControls />

          <div className="side-status">

            <span className={`dot ${mode === "live" ? "dot-live" : "dot-idle"}`} />

            {mode === "live"
              ? "Live data mode"
              : mode === "demo"
                ? "Simulation mode"
                : "Connecting to API"}

          </div>

          <p>
            India · Environmental monitoring
          </p>

          {!publicAccess && <a
            href={
              (import.meta.env.VITE_API_BASE || "")
              + "/docs"
            }
            target="_blank"
            rel="noreferrer"
          >
            API documentation
            <ArrowUpRight size={13} />
          </a>}

        </div>

      </aside>


      {/* MAIN WORKSPACE */}

      <main id="workspace-content" tabIndex={-1}>

        <header className="workspace-header" onKeyDown={event => {
          if (event.key === "Escape" && menu) {
            setMenu(false);
            menuButton.current?.focus();
          }
        }}>
        <div className="top">

          <div className="flex items-center gap-3">

            <button
              className="mobile-menu"
              ref={menuButton}
              type="button"
              aria-label={menu ? "Close navigation" : "Open navigation"}
              aria-expanded={menu}
              aria-controls="mobile-navigation"
              onClick={() => setMenu(value => !value)}
            >
              {menu ? <X aria-hidden="true" /> : <Menu aria-hidden="true" />}
            </button>

            <div className="breadcrumb">
              <span className="breadcrumb-home">AirSense / </span>{tab}
            </div>

          </div>

          <div className="top-actions">
          <WorkspaceCommand groups={nav} current={tab} onNavigate={navigate} />
          <ThemeControl theme={theme} />
          <span className="status">

            <span className={`dot ${mode === "live" ? "dot-live" : "dot-idle"}`} />

            {mode === "live"
              ? "Live data mode"
              : mode === "demo"
                ? "Simulation mode"
                : "Connecting"}

          </span>
          </div>
        </div>
        <div className="mobile-navigation" id="mobile-navigation" hidden={!menu}>
          <WorkspaceNav tab={tab} navigate={navigate} />
          <div className="mobile-session"><SessionControls /></div>
        </div>
        </header>

        <div className="content">

          <StudioReveal key={tab} className="page-heading">

            <div>


              <h1 ref={heading} tabIndex={-1}>{headings[tab][0]}</h1>

              <p>{headings[tab][1]}</p>
              <div className="compact-mode" aria-live="polite">
                {mode === "live" ? "Live data mode" : mode === "demo" ? "Simulation mode" : "Connecting to API"}
                {publicAccess ? " · Public access · No login required" : ""}
              </div>

            </div>

          </StudioReveal>

          <ErrorMessage message={error} />

          {!mode && connecting ? <LoadingCards label="Connecting to AirSense…" /> : !mode ? (
            <Panel title="AirSense connection">

              <Empty>
                {connecting
                  ? "Connecting to FastAPI…"
                  : "Backend connection unavailable."}
              </Empty>

              <RefreshButton
                busy={connecting}
                onClick={initialize}
                label="Retry connection"
              />

            </Panel>
          ) : (
            <>

              {tab === "Overview" && (
                <Overview
                  mode={mode}
                  navigate={navigate}
                />
              )}

              {tab === "CPCB stations" && <CpcbWorkspace />}
              {tab === "Nationwide AQI" && <NationwideWorkspace />}
              {tab === "Satellite" && <SatelliteWorkspace />}

              {tab === "Predict AQI" && (
                <ManualPage />
              )}

              {tab === "Temporal forecast" && (
                <TemporalPage mode={mode} />
              )}

              {tab === "Pollution map" && (
                <PollutionMap />
              )}

              {tab === "Monitoring & alerts" && (
                <MonitoringPage />
              )}

              {tab === "Advanced analytics" && (
                <AnalyticsWorkspace />
              )}

              {tab === "History" && (
                <HistoryPage />
              )}

              {tab === "Model insights" && (
                <InsightsPage />
              )}

            </>
          )}


          <footer>

            AirSense · Environmental monitoring

            <span>
              <a href="https://github.com/uday-reddy27/AirSense" target="_blank" rel="noreferrer">Project source</a>
            </span>

          </footer>

        </div>

      </main>

    </div>
  );
}


// ================================================
// 15. RENDER THE APPLICATION
// ================================================

function Root() {
  const theme = useThemePreference();
  return <MotionConfig reducedMotion="user"><SecurityGate><App theme={theme} /></SecurityGate></MotionConfig>;
}

createRoot(document.getElementById("root")).render(<Root />);

// AIRSENSE_PHASE10_INSTALLED
