
import React, {
  useEffect,
  useState
} from "react";

import {
  MapContainer,
  TileLayer,
  CircleMarker,
  Popup,
  Tooltip as MapTooltip
} from "react-leaflet";

import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend
} from "recharts";

import {
  RefreshCw,
  MapPin,
  Activity,
  AlertTriangle,
  Clock3,
  Info
} from "lucide-react";

import "leaflet/dist/leaflet.css";
import "./geo.css";


// ================================================
// 1. CONFIGURATION
// ================================================

const CITIES = [
  {
    name: "Hyderabad",
    position: [17.3850, 78.4867]
  },
  {
    name: "Delhi",
    position: [28.6139, 77.2090]
  },
  {
    name: "Mumbai",
    position: [19.0760, 72.8777]
  },
  {
    name: "Bengaluru",
    position: [12.9716, 77.5946]
  },
  {
    name: "Chennai",
    position: [13.0827, 80.2707]
  },
  {
    name: "Kolkata",
    position: [22.5726, 88.3639]
  }
];

const BANDS = [
  ["Good", 0, 50, "#32ad7e"],
  ["Satisfactory", 51, 100, "#8bb64b"],
  ["Moderate", 101, 200, "#e2ad37"],
  ["Poor", 201, 300, "#ec853e"],
  ["Very poor", 301, 400, "#db6261"],
  ["Severe", 401, 500, "#a64d76"]
];

const REFRESH_INTERVAL = 60000;

const TILE_URL =
  import.meta.env.VITE_TILE_URL
  || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

const TILE_ATTRIBUTION =
  import.meta.env.VITE_TILE_ATTRIBUTION
  || '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';


// ================================================
// 2. UTILITY FUNCTIONS
// ================================================

function colorFor(value) {
  if (!Number.isFinite(value)) {
    return "#94a3b8";
  }

  return (
    BANDS.find(band => value <= band[2])?.[3]
    || "#a64d76"
  );
}

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? "—"
    : date.toLocaleString();
}

function formatNumber(value) {
  return Number.isFinite(value)
    ? value.toFixed(2)
    : "—";
}

function ageHours(value) {
  if (!value) return Infinity;

  const timestamp = new Date(value).getTime();

  if (!Number.isFinite(timestamp)) {
    return Infinity;
  }

  return (Date.now() - timestamp) / 3600000;
}

function forecastState(row) {
  if (row.error) {
    return "unavailable";
  }

  const forecast = row.forecast;

  if (!forecast) {
    return "missing";
  }

  const age = ageHours(forecast.observed_at);

  const target = new Date(
    forecast.target_at
  ).getTime();

  if (
    !Number.isFinite(forecast.predicted_aqi)
    || forecast.predicted_aqi < 0
    || forecast.predicted_aqi > 500
    || !Number.isFinite(target)
    || !Number.isFinite(age)
    || age < 0
  ) {
    return "unavailable";
  }

  if (age > 6 || target <= Date.now()) {
    return "stale";
  }

  return "fresh";
}


// ================================================
// 3. BACKEND COMMUNICATION
// ================================================

async function readApi(path, signal) {
  const base =
    import.meta.env.VITE_API_BASE || "";

  const response = await fetch(
    `${base}/api${path}`,
    {
      signal,
      cache: "no-store"
    }
  );

  if (!response.ok) {
    throw new Error(
      `API request failed (HTTP ${response.status})`
    );
  }

  return response.json();
}


// ================================================
// 4. READ LATEST SAVED FORECASTS
// ================================================

async function loadMapData(signal) {
  const rows = await Promise.all(
    CITIES.map(async city => {
      try {
        const data = await readApi(
          "/temporal/history?limit=1&city="
          + encodeURIComponent(city.name),
          signal
        );

        return {
          ...city,
          forecast: data.items?.[0] || null,
          error: ""
        };

      } catch (error) {
        if (signal.aborted) {
          throw error;
        }

        return {
          ...city,
          forecast: null,
          error: error.message
        };
      }
    })
  );

  return rows;
}


// ================================================
// 5. READ MONITORING DATA
// ================================================

async function loadMonitoringData(signal) {
  const [status, alerts, logs] =
    await Promise.all([
      readApi("/monitoring/status", signal),
      readApi("/monitoring/alerts", signal),
      readApi("/monitoring/logs?limit=100", signal)
    ]);

  return {
    status,
    alerts,
    logs
  };
}


// ================================================
// 6. AUTOMATIC REFRESH HOOK
// ================================================

function usePolling(loader) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [updated, setUpdated] = useState(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    let timer;

    const controller = new AbortController();

    async function refresh() {
      if (!active) return;

      setBusy(true);

      try {
        const result = await loader(
          controller.signal
        );

        if (active) {
          setData(result);
          setUpdated(new Date().toISOString());
          setError("");
        }

      } catch (err) {
        if (active && !controller.signal.aborted) {
          setError(err.message);
        }

      } finally {
        if (active) {
          setBusy(false);

          timer = setTimeout(
            refresh,
            REFRESH_INTERVAL
          );
        }
      }
    }

    refresh();

    return () => {
      active = false;
      controller.abort();
      clearTimeout(timer);
    };

  }, [loader, revision]);

  return {
    data,
    busy,
    error,
    updated,
    refresh: () => {
      setRevision(previous => previous + 1);
    }
  };
}


// ================================================
// 7. REUSABLE UI COMPONENTS
// ================================================

function RefreshBar({
  busy,
  updated,
  refresh
}) {
  return (
    <div className="geo-toolbar">
      <div className="geo-update">
        <Clock3 size={16} />

        <span>
          Last refresh: {formatDate(updated)}
          {" · "}Auto-refresh every 60 seconds
        </span>
      </div>

      <button
        className="secondary"
        onClick={refresh}
        disabled={busy}
      >
        <RefreshCw
          size={16}
          className={busy ? "spin" : ""}
        />

        {busy ? "Refreshing…" : "Refresh records"}
      </button>
    </div>
  );
}


function GeoNotice({ children }) {
  return (
    <div className="notice">
      <Info size={19} />
      <div>{children}</div>
    </div>
  );
}


function GeoError({ message }) {
  if (!message) return null;

  return (
    <div className="error" role="alert">
      <AlertTriangle size={18} />
      {message}
    </div>
  );
}


function MetricCard({
  label,
  value,
  description
}) {
  return (
    <div className="panel metric">
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{description}</small>
    </div>
  );
}


function StatusLabel({ state }) {
  return (
    <span className={`geo-status geo-${state}`}>
      {state.replaceAll("_", " ")}
    </span>
  );
}


// ================================================
// 8. INTERACTIVE POLLUTION MAP
// ================================================

export function PollutionMap() {
  const {
    data,
    busy,
    error,
    updated,
    refresh
  } = usePolling(loadMapData);

  const [selectedCity, setSelectedCity] =
    useState("Hyderabad");

  const [showUnavailable, setShowUnavailable] =
    useState(true);

  const [tileError, setTileError] =
    useState(false);

  const rows = data || CITIES.map(city => ({
    ...city,
    forecast: null,
    error: ""
  }));

  const fresh = rows
    .filter(row => forecastState(row) === "fresh")
    .sort(
      (a, b) =>
        b.forecast.predicted_aqi
        - a.forecast.predicted_aqi
    );

  const alertCount = fresh.filter(
    row => row.forecast.predicted_aqi >= 201
  ).length;

  const selected = rows.find(
    row => row.name === selectedCity
  );

  const selectedForecast = selected?.forecast;

  const selectedState = selected
    ? forecastState(selected)
    : "missing";

  const chartData = fresh.map(row => ({
    city: row.name,
    current: row.forecast.current_aqi,
    predicted: row.forecast.predicted_aqi
  }));

  const visibleRows = rows.filter(
    row =>
      showUnavailable
      || forecastState(row) === "fresh"
  );

  return (
    <div className="geo-workspace">

      <GeoNotice>
        <strong>Geographical forecast intelligence.</strong>

        {" "}Map values represent saved 24-hour
        AQI proxy forecasts, not official CPCB
        station observations. Marker positions
        represent approximate city centers.
      </GeoNotice>

      <GeoError message={error} />

      {rows.some(row => row.error) && (
        <GeoNotice>
          Some city records could not be retrieved.
          Those cities are marked unavailable.
        </GeoNotice>
      )}

      <RefreshBar
        busy={busy}
        updated={updated}
        refresh={refresh}
      />

      <div className="metric-grid">

        <MetricCard
          label="Supported cities"
          value={CITIES.length}
          description="Trained city locations"
        />

        <MetricCard
          label="Fresh forecasts"
          value={`${fresh.length}/6`}
          description="Inputs no older than six hours"
        />

        <MetricCard
          label="Forecast alerts"
          value={alertCount}
          description="Fresh predictions at least 201"
        />

        <MetricCard
          label="Highest fresh forecast"
          value={
            fresh.length
              ? fresh[0].forecast.predicted_aqi
              : "—"
          }
          description={
            fresh.length
              ? fresh[0].name
              : "No fresh records"
          }
        />

      </div>


      {/* INTERACTIVE MAP */}

      <section className="panel">

        <div className="panel-head">
          <div>
            <h2>India pollution forecast map</h2>
            <p>
              Select a city marker to explore its
              latest saved forecast.
            </p>
          </div>

          <MapPin size={24} />
        </div>

        <div className="geo-toolbar">
          <label className="geo-checkbox">
            <input
              type="checkbox"
              checked={showUnavailable}
              onChange={event =>
                setShowUnavailable(
                  event.target.checked
                )
              }
            />

            Show stale and unavailable cities
          </label>

          <span className="geo-muted">
            Latest saved record per city
          </span>
        </div>

        {tileError && (
          <GeoNotice>
            Some map tiles failed to load.
            Forecast values remain available below.
          </GeoNotice>
        )}

        <MapContainer
          center={[22.5, 80.5]}
          zoom={5}
          minZoom={4}
          maxZoom={12}
          scrollWheelZoom={false}
          className="geo-map"
        >

          <TileLayer
            url={TILE_URL}
            attribution={TILE_ATTRIBUTION}
            maxZoom={12}
            eventHandlers={{
              tileerror: () => setTileError(true)
            }}
          />

          {visibleRows.map(row => {
            const state = forecastState(row);

            const forecast = row.forecast;

            const color = state === "fresh"
              ? colorFor(forecast.predicted_aqi)
              : "#94a3b8";

            return (
              <CircleMarker
                key={row.name}
                center={row.position}
                radius={
                  selectedCity === row.name
                    ? 19
                    : 15
                }
                pathOptions={{
                  color: "#ffffff",
                  weight: 3,
                  fillColor: color,
                  fillOpacity: 0.9,
                  dashArray:
                    state === "fresh"
                      ? undefined
                      : "4 3"
                }}
                eventHandlers={{
                  click: () =>
                    setSelectedCity(row.name)
                }}
              >

                <MapTooltip
                  permanent
                  direction="top"
                  offset={[0, -12]}
                >
                  <strong>
                    {row.name}
                    {" · "}
                    {state === "fresh"
                      ? forecast.predicted_aqi
                      : state}
                  </strong>
                </MapTooltip>

                <Popup>
                  <div className="geo-popup">

                    <h3>{row.name}</h3>

                    <StatusLabel state={state} />

                    {forecast && (
                      <>
                        <p>
                          Saved AQI proxy forecast:
                          {" "}
                          <strong>
                            {forecast.predicted_aqi}
                          </strong>
                        </p>

                        <p>
                          Category: {forecast.category}
                        </p>

                        <p>
                          Input time:
                          {" "}
                          {formatDate(
                            forecast.observed_at
                          )}
                        </p>

                        <p>
                          Target time:
                          {" "}
                          {formatDate(
                            forecast.target_at
                          )}
                        </p>
                      </>
                    )}

                    {!forecast && (
                      <p>
                        No forecast is available.
                      </p>
                    )}

                  </div>
                </Popup>

              </CircleMarker>
            );
          })}

        </MapContainer>

        <div className="geo-legend">
          {BANDS.map(
            ([name, min, max, color]) => (
              <div key={name}>
                <i style={{ background: color }} />
                <span>
                  {name} ({min}–{max})
                </span>
              </div>
            )
          )}

          <div>
            <i style={{ background: "#94a3b8" }} />
            <span>Stale / unavailable</span>
          </div>
        </div>

        <p className="small-note">
          The map shows city-level forecasts,
          not a continuous pollution heatmap.
          {" "}
          <a
            href="https://www.openstreetmap.org/fixthemap"
            target="_blank"
            rel="noreferrer"
          >
            Report a map issue
          </a>
        </p>

      </section>


      {/* CITY DETAILS */}

      <div className="two-grid">

        <section className="panel">

          <div className="panel-head">
            <div>
              <h2>Selected city intelligence</h2>
              <p>Latest stored forecast details</p>
            </div>
          </div>

          <label className="field">
            Select city

            <select
              className="geo-select"
              value={selectedCity}
              onChange={event =>
                setSelectedCity(event.target.value)
              }
            >
              {CITIES.map(city => (
                <option
                  key={city.name}
                  value={city.name}
                >
                  {city.name}
                </option>
              ))}
            </select>
          </label>

          <StatusLabel state={selectedState} />

          {selectedForecast ? (
            <>
              <div className="geo-aqi">

                <strong
                  style={{
                    color:
                      selectedState === "fresh"
                        ? colorFor(
                            selectedForecast.predicted_aqi
                          )
                        : "#94a3b8"
                  }}
                >
                  {selectedForecast.predicted_aqi}
                </strong>

                <span>
                  Saved predicted AQI proxy / 500
                </span>

              </div>

              {[
                [
                  "Current AQI proxy at input time",
                  formatNumber(
                    selectedForecast.current_aqi
                  )
                ],
                [
                  "Predicted change",
                  formatNumber(
                    selectedForecast.predicted_change
                  )
                ],
                [
                  "Category",
                  selectedForecast.category
                ],
                [
                  "Algorithm",
                  selectedForecast.algorithm
                ],
                [
                  "Features",
                  selectedForecast.feature_count
                ],
                [
                  "Input time",
                  formatDate(
                    selectedForecast.observed_at
                  )
                ],
                [
                  "Target time",
                  formatDate(
                    selectedForecast.target_at
                  )
                ],
                [
                  "Model version",
                  selectedForecast.model_version
                    ?.slice(0, 12) || "—"
                ]
              ].map(([label, value]) => (
                <div
                  className="context-row"
                  key={label}
                >
                  <span>{label}</span>
                  <strong>{value}</strong>
                </div>
              ))}

              {selectedState !== "fresh" && (
                <p className="small-note">
                  This record is not a fresh forecast.
                  It is displayed for historical context.
                </p>
              )}

            </>
          ) : (
            <div className="empty">
              No saved forecast for this city.
              Run the monitoring worker or generate
              an advanced forecast first.
            </div>
          )}

        </section>


        {/* CITY RANKING */}

        <section className="panel">

          <div className="panel-head">
            <div>
              <h2>City pollution comparison</h2>
              <p>Fresh forecasts · highest to lowest</p>
            </div>
          </div>

          {fresh.length ? (
            <div className="geo-ranking">

              {fresh.map((row, index) => (
                <button
                  type="button"
                  className="geo-rank-row"
                  key={row.name}
                  onClick={() =>
                    setSelectedCity(row.name)
                  }
                >

                  <div className="geo-rank-heading">
                    <strong>
                      {index + 1}. {row.name}
                    </strong>

                    <strong>
                      {row.forecast.predicted_aqi}
                    </strong>
                  </div>

                  <div className="geo-bar-track">
                    <div
                      className="geo-bar-fill"
                      style={{
                        width:
                          `${row.forecast.predicted_aqi / 5}%`,
                        background:
                          colorFor(
                            row.forecast.predicted_aqi
                          )
                      }}
                    />
                  </div>

                  <small>
                    {row.forecast.category}
                    {" · Target: "}
                    {formatDate(
                      row.forecast.target_at
                    )}
                  </small>

                </button>
              ))}

            </div>
          ) : (
            <div className="empty">
              No fresh forecasts to compare.
            </div>
          )}

          <p className="small-note">
            City forecasts may have different
            observation times and model versions.
            This is a comparison of available
            predictions, not a synchronized ranking
            of measured air pollution.
          </p>

        </section>

      </div>


      {/* CITY COMPARISON CHART */}

      <section className="panel">

        <div className="panel-head">
          <div>
            <h2>Current versus predicted AQI proxy</h2>

            <p>
              Current proxy at model input time
              compared with its 24-hour forecast
            </p>
          </div>
        </div>

        {chartData.length ? (
          <ResponsiveContainer
            width="100%"
            height={320}
          >
            <BarChart data={chartData}>

              <CartesianGrid
                strokeDasharray="3 3"
                vertical={false}
              />

              <XAxis
                dataKey="city"
                tick={{ fontSize: 11 }}
              />

              <YAxis domain={[0, 500]} />

              <Tooltip />
              <Legend />

              <Bar
                dataKey="current"
                name="Current AQI proxy"
                fill="#94a3b8"
                radius={[4, 4, 0, 0]}
              />

              <Bar
                dataKey="predicted"
                name="Predicted AQI proxy"
                fill="#39877c"
                radius={[4, 4, 0, 0]}
              />

            </BarChart>
          </ResponsiveContainer>
        ) : (
          <div className="empty">
            Fresh forecasts are required for
            this comparison.
          </div>
        )}

      </section>


      {/* ENVIRONMENTAL DATA */}

      {selectedForecast?.measurements && (
        <section className="panel">

          <div className="panel-head">
            <div>
              <h2>
                {selectedCity} environmental inputs
              </h2>

              <p>
                Stored model inputs · {
                  formatDate(
                    selectedForecast.observed_at
                  )
                }
              </p>
            </div>
          </div>

          <div className="geo-measurements">

            {[
              ["pm25", "PM2.5", "µg/m³"],
              ["pm10", "PM10", "µg/m³"],
              ["no2", "NO₂", "µg/m³"],
              ["so2", "SO₂", "µg/m³"],
              ["co", "CO", "µg/m³"],
              ["o3", "O₃", "µg/m³"],
              ["temperature", "Temperature", "°C"],
              ["humidity", "Humidity", "%"],
              ["wind_speed", "Wind speed", "m/s"],
              ["pressure", "Pressure", "hPa"]
            ].map(([key, label, unit]) => (
              <div
                className="pollutant"
                key={key}
              >
                <span>{label}</span>

                <strong>
                  {formatNumber(
                    selectedForecast.measurements[key]
                  )}
                </strong>

                <small>{unit}</small>
              </div>
            ))}

          </div>

        </section>
      )}

    </div>
  );
}


// ================================================
// 9. INTEGRATED MONITORING AND ALERTS
// ================================================

export function MonitoringPage() {
  const {
    data,
    busy,
    error,
    updated,
    refresh
  } = usePolling(loadMonitoringData);

  const cities = data?.status?.cities || [];
  const alerts = data?.alerts?.items || [];
  const logs = data?.logs?.items || [];

  const recentSuccess = cities.filter(city =>
    ["saved", "reused"].includes(city.status)
    && ageHours(city.finished_at) >= 0
    && ageHours(city.finished_at) <= 2
  ).length;

  const failedCities = cities.filter(
    city => city.status === "error"
  ).length;

  const futureAlerts = alerts.filter(alert =>
    new Date(alert.target_at).getTime()
    > Date.now()
  ).length;

  const [filter, setFilter] =
    useState("all");

  const visibleLogs = logs.filter(log =>
    filter === "all"
    || log.status === filter
  );

  return (
    <div className="geo-workspace">

      <GeoNotice>
        <strong>Automatic hourly monitoring.</strong>

        {" "}The worker generates forecasts independently
        of the browser. Displayed statuses represent
        stored execution attempts, not a continuous
        worker heartbeat. Alerts are experimental
        forecast notifications.
      </GeoNotice>

      <GeoError message={
        error
          ? `${error}. Displayed records may be outdated.`
          : ""
      } />

      <RefreshBar
        busy={busy}
        updated={updated}
        refresh={refresh}
      />

      <div className="metric-grid">

        <MetricCard
          label="Monitored cities"
          value={cities.length}
          description="Reported monitoring locations"
        />

        <MetricCard
          label="Recent successful attempts"
          value={recentSuccess}
          description="Within the previous two hours"
        />

        <MetricCard
          label="Latest failed attempts"
          value={failedCities}
          description="City-level monitoring failures"
        />

        <MetricCard
          label="Upcoming forecast alerts"
          value={futureAlerts}
          description="From the latest returned alert records"
        />

      </div>


      {/* MONITORING STATUS */}

      <section className="panel">

        <div className="panel-head">
          <div>
            <h2>Monitoring execution status</h2>

            <p>
              {data?.status?.schedule
                || "Waiting for monitoring information"}
            </p>
          </div>

          <Activity size={24} />
        </div>

        <div className="geo-city-grid">

          {cities.map(city => {
            const age = ageHours(city.finished_at);

            const old =
              Number.isFinite(age)
              && age > 2;

            return (
              <div
                className="geo-city-card"
                key={city.city}
              >

                <div className="geo-city-heading">
                  <strong>{city.city}</strong>

                  <StatusLabel state={city.status} />
                </div>

                <p>
                  {city.message
                    || "No monitoring attempt recorded"}
                </p>

                <small>
                  Last attempt:
                  {" "}
                  {formatDate(city.finished_at)}
                </small>

                {old && (
                  <p className="geo-stale-warning">
                    No recorded attempt in the
                    previous two hours.
                  </p>
                )}

              </div>
            );
          })}

        </div>

        {!cities.length && (
          <div className="empty">
            {busy
              ? "Loading monitoring status…"
              : "Monitoring status unavailable."}
          </div>
        )}

      </section>


      {/* ALERTS TABLE */}

      <section className="panel">

        <div className="panel-head">
          <div>
            <h2>Air quality forecast alerts</h2>

            <p>
              AQI proxy threshold:
              {" "}
              {data?.alerts?.threshold ?? 201}
              {" · Includes past and upcoming forecasts"}
            </p>
          </div>

          <AlertTriangle size={23} />
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>City</th>
                <th>Predicted AQI proxy</th>
                <th>Category</th>
                <th>Target time</th>
                <th>Forecast status</th>
                <th>Record ID</th>
              </tr>
            </thead>

            <tbody>

              {alerts.map(alert => {
                const upcoming =
                  new Date(alert.target_at).getTime()
                  > Date.now();

                return (
                  <tr key={alert.forecast_id}>

                    <td>{alert.city}</td>

                    <td
                      className="font-bold"
                      style={{
                        color: colorFor(
                          alert.predicted_aqi
                        )
                      }}
                    >
                      {alert.predicted_aqi}
                    </td>

                    <td>{alert.category}</td>

                    <td>
                      {formatDate(alert.target_at)}
                    </td>

                    <td>
                      <StatusLabel
                        state={
                          upcoming
                            ? "upcoming"
                            : "expired"
                        }
                      />
                    </td>

                    <td>{alert.forecast_id}</td>

                  </tr>
                );
              })}

            </tbody>
          </table>

          {!alerts.length && (
            <div className="empty">
              {busy
                ? "Loading alerts…"
                : data
                  ? "No returned forecasts meet the alert threshold."
                  : "Alert information unavailable."}
            </div>
          )}

        </div>

      </section>


      {/* EXECUTION HISTORY */}

      <section className="panel">

        <div className="panel-head">
          <div>
            <h2>Monitoring execution logs</h2>

            <p>Latest 100 recorded attempts</p>
          </div>
        </div>

        <label className="field">
          Filter execution status

          <select
            className="geo-select"
            value={filter}
            onChange={event =>
              setFilter(event.target.value)
            }
          >
            <option value="all">All statuses</option>
            <option value="saved">Saved</option>
            <option value="reused">Reused</option>
            <option value="error">Failed</option>
          </select>
        </label>

        <div className="table-wrap">

          <table>
            <thead>
              <tr>
                <th>City</th>
                <th>Completed</th>
                <th>Status</th>
                <th>Details</th>
                <th>Forecast ID</th>
              </tr>
            </thead>

            <tbody>

              {visibleLogs.map(log => (
                <tr key={log.id}>

                  <td>{log.city}</td>

                  <td>
                    {formatDate(log.finished_at)}
                  </td>

                  <td>
                    <StatusLabel state={log.status} />
                  </td>

                  <td>{log.message}</td>

                  <td>{log.forecast_id ?? "—"}</td>

                </tr>
              ))}

            </tbody>

          </table>

          {!visibleLogs.length && (
            <div className="empty">
              No execution records for this selection.
            </div>
          )}

        </div>

      </section>

    </div>
  );
}