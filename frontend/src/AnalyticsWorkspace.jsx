
import React, {
  useEffect,
  useState
} from "react";

import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend
} from "recharts";

import {
  Activity,
  CalendarDays,
  Download,
  Printer,
  RefreshCw,
  Info,
  AlertCircle
} from "lucide-react";

import "./analytics.css";


// ==================================================
// 1. CONFIGURATION
// ==================================================

const CITIES = [
  "Hyderabad",
  "Delhi",
  "Mumbai",
  "Bengaluru",
  "Chennai",
  "Kolkata"
];

const POLLUTANTS = [
  ["pm25", "PM2.5"],
  ["pm10", "PM10"],
  ["no2", "NO₂"],
  ["so2", "SO₂"],
  ["co", "CO"],
  ["o3", "O₃"]
];

const BASE =
  import.meta.env.VITE_API_BASE || "";


// ==================================================
// 2. UTILITY FUNCTIONS
// ==================================================

function number(value, digits = 2) {
  return Number.isFinite(value)
    ? value.toLocaleString(undefined, {
        maximumFractionDigits: digits
      })
    : "—";
}

function percent(value) {
  return Number.isFinite(value)
    ? `${number(value)}%`
    : "—";
}

function stamp(value) {
  if (!value) return "—";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? "—"
    : date.toLocaleString();
}

function period(days) {
  const end = new Date();

  const start = new Date(end);

  start.setUTCDate(
    start.getUTCDate() - days + 1
  );

  return {
    start: start.toISOString().slice(0, 10),
    end: end.toISOString().slice(0, 10)
  };
}

function queryString(filters) {
  return new URLSearchParams(
    filters
  ).toString();
}


// ==================================================
// 3. ANALYTICS API CLIENT
// ==================================================

async function read(path, signal) {
  const response = await fetch(
    `${BASE}/api/analytics${path}`,
    {
      signal,
      cache: "no-store"
    }
  );

  const data = await response.json();

  if (!response.ok) {
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : `Request failed (HTTP ${response.status})`
    );
  }

  return data;
}


// ==================================================
// 4. SHARED UI COMPONENTS
// ==================================================

function Panel({
  title,
  sub,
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
      </div>

      {children}

    </section>
  );
}


function Metrics({ items }) {
  return (
    <div className="metric-grid">

      {items.map(([label, value, description]) => (
        <div
          className="panel metric"
          key={label}
        >
          <span>{label}</span>
          <strong>{value}</strong>
          <small>{description}</small>
        </div>
      ))}

    </div>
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


function Empty({ children }) {
  return (
    <div className="empty">

      <Activity size={28} />

      <p>{children}</p>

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


// ==================================================
// 5. HISTORICAL AQI TREND
// ==================================================

function AQITrend({ daily }) {
  return (
    <Panel
      title="Historical AQI proxy trend"
      sub="Daily averages grouped by environmental input date (UTC)"
      className="analytics-chart"
    >

      {daily.some(row => row.count > 0) ? (
        <ResponsiveContainer
          width="100%"
          height={320}
        >
          <LineChart data={daily}>

            <CartesianGrid
              strokeDasharray="3 3"
              vertical={false}
            />

            <XAxis
              dataKey="date"
              tick={{ fontSize: 11 }}
              minTickGap={25}
            />

            <YAxis domain={[0, 500]} />

            <Tooltip />
            <Legend />

            <Line
              type="linear"
              dataKey="current"
              name="Mean input AQI proxy"
              stroke="#94a3b8"
              strokeWidth={2}
              connectNulls={false}
              dot={false}
            />

            <Line
              type="linear"
              dataKey="predicted"
              name="Mean 24-hour forecast"
              stroke="#39877c"
              strokeWidth={2.5}
              connectNulls={false}
              dot={false}
            />

          </LineChart>
        </ResponsiveContainer>
      ) : (
        <Empty>
          No saved forecasts in this period.
        </Empty>
      )}

      <p className="small-note">
        Missing days remain missing. These are saved
        environmental input proxies and predictions,
        not independently measured station AQI.
        When all cities are selected, daily averages
        are weighted by the number of available records.
      </p>

    </Panel>
  );
}


// ==================================================
// 6. POLLUTANT TREND ANALYTICS
// ==================================================

function PollutantTrend({ daily }) {
  const [pollutant, setPollutant] =
    useState("pm25");

  const label = POLLUTANTS.find(
    item => item[0] === pollutant
  )?.[1];

  const chartData = daily.map(row => ({
    date: row.date,
    value: row.pollutants[pollutant]
  }));

  return (
    <Panel
      title="Pollutant concentration analysis"
      sub="Daily averages of stored forecast inputs"
      className="analytics-chart"
    >

      <label className="field">

        Select pollutant

        <select
          className="geo-select"
          value={pollutant}
          onChange={event =>
            setPollutant(event.target.value)
          }
        >
          {POLLUTANTS.map(([key, name]) => (
            <option
              key={key}
              value={key}
            >
              {name}
            </option>
          ))}
        </select>

      </label>

      {chartData.some(
        row => Number.isFinite(row.value)
      ) ? (
        <ResponsiveContainer
          width="100%"
          height={280}
        >

          <LineChart data={chartData}>

            <CartesianGrid
              strokeDasharray="3 3"
              vertical={false}
            />

            <XAxis
              dataKey="date"
              tick={{ fontSize: 11 }}
              minTickGap={20}
            />

            <YAxis
              domain={[0, "auto"]}
              tick={{ fontSize: 11 }}
            />

            <Tooltip
              formatter={value =>
                `${number(value)} µg/m³`
              }
            />

            <Line
              type="linear"
              dataKey="value"
              name={label}
              stroke="#39877c"
              strokeWidth={2.5}
              connectNulls={false}
            />

          </LineChart>

        </ResponsiveContainer>
      ) : (
        <Empty>
          No pollutant records for this period.
        </Empty>
      )}

      <p className="small-note">
        All pollutant concentrations are shown
        in µg/m³. These are averages of saved
        model inputs, not regulatory exposure averages.
      </p>

    </Panel>
  );
}


// ==================================================
// 7. CITY-WISE STATISTICAL ANALYTICS
// ==================================================

function CityAnalytics({ cities }) {
  const chart = cities.filter(
    row => row.count > 0
  );

  return (
    <Panel
      title="City-wise statistical comparison"
      sub="Selected dates and model version"
    >

      {chart.length > 0 && (
        <div className="analytics-chart">

          <ResponsiveContainer
            width="100%"
            height={300}
          >

            <BarChart data={chart}>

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
                name="Average input AQI proxy"
                fill="#94a3b8"
                radius={[4, 4, 0, 0]}
              />

              <Bar
                dataKey="predicted"
                name="Average forecast"
                fill="#39877c"
                radius={[4, 4, 0, 0]}
              />

            </BarChart>

          </ResponsiveContainer>

        </div>
      )}

      <div className="table-wrap">

        <table>

          <thead>
            <tr>
              <th>City</th>
              <th>Records</th>
              <th>Average forecast</th>
              <th>Minimum</th>
              <th>Maximum</th>
              <th>Alerts</th>
              <th>Matched outcomes</th>
              <th>Operational MAE</th>
            </tr>
          </thead>

          <tbody>

            {cities.map(row => (
              <tr key={row.city}>

                <td>{row.city}</td>

                <td>{number(row.count, 0)}</td>

                <td>{number(row.predicted)}</td>

                <td>{number(row.minimum)}</td>

                <td>{number(row.maximum)}</td>

                <td>{number(row.alerts, 0)}</td>

                <td>
                  {number(row.evaluation.matched, 0)}
                </td>

                <td>
                  {number(row.evaluation.mae)}
                </td>

              </tr>
            ))}

          </tbody>

        </table>

      </div>

      <p className="small-note">
        City averages may represent different
        available input hours. Alert counts
        represent forecast records at or above 201,
        not distinct pollution events.
      </p>

    </Panel>
  );
}


// ==================================================
// 8. POST-TRAINING MODEL EVALUATION
// ==================================================

function Evaluation({ result, daily }) {
  const comparison = result.matched
    ? [
        {
          name: "Persistence",
          mae: result.persistence_mae
        },
        {
          name: "Residual XGBoost",
          mae: result.mae
        }
      ]
    : [];

  const trend = daily.map(row => ({
    date: row.date,
    model: row.evaluation.mae,
    baseline: row.evaluation.persistence_mae
  }));

  return (
    <Panel
      title="Forecast-versus-outcome evaluation"
      sub="Operational evaluation using matching later AQI proxies"
    >

      <Notice>
        Evaluation requires an exact 24-hour
        timestamp match for the same city and
        model version. Missing outcomes are
        excluded rather than estimated.
      </Notice>

      <Metrics
        items={[
          [
            "Matched forecasts",
            number(result.matched, 0),
            "Evaluable predictions"
          ],
          [
            "Pending forecasts",
            number(result.pending, 0),
            "Target time not yet reached"
          ],
          [
            "Missing outcomes",
            number(result.missing_outcome, 0),
            "No matching later record"
          ],
          [
            "Operational MAE",
            number(result.mae),
            "Matched forecast error"
          ]
        ]}
      />

      <div className="analytics-stat-grid">

        {[
          ["RMSE", number(result.rmse)],
          [
            "Persistence MAE",
            number(result.persistence_mae)
          ],
          [
            "MAE improvement",
            percent(result.improvement_percent)
          ],
          [
            "Invalid issue times",
            number(result.invalid_issue_time, 0)
          ]
        ].map(([label, value]) => (
          <div
            key={label}
            className="context-row"
          >
            <span>{label}</span>
            <strong>{value}</strong>
          </div>
        ))}

      </div>

      {result.matched > 0 ? (
        <div className="two-grid analytics-chart">

          <div className="analytics-inner-card">

            <h3>Model vs persistence</h3>

            <ResponsiveContainer
              width="100%"
              height={260}
            >

              <BarChart data={comparison}>

                <CartesianGrid
                  strokeDasharray="3 3"
                />

                <XAxis
                  dataKey="name"
                  tick={{ fontSize: 11 }}
                />

                <YAxis />

                <Tooltip />

                <Bar
                  dataKey="mae"
                  name="MAE"
                  fill="#39877c"
                />

              </BarChart>

            </ResponsiveContainer>

          </div>

          <div className="analytics-inner-card">

            <h3>Daily prediction error</h3>

            <ResponsiveContainer
              width="100%"
              height={260}
            >

              <LineChart data={trend}>

                <CartesianGrid
                  strokeDasharray="3 3"
                />

                <XAxis
                  dataKey="date"
                  tick={{ fontSize: 10 }}
                />

                <YAxis />

                <Tooltip />
                <Legend />

                <Line
                  dataKey="model"
                  name="Model MAE"
                  stroke="#39877c"
                  strokeWidth={2}
                  connectNulls={false}
                />

                <Line
                  dataKey="baseline"
                  name="Persistence MAE"
                  stroke="#94a3b8"
                  strokeWidth={2}
                  connectNulls={false}
                />

              </LineChart>

            </ResponsiveContainer>

          </div>

        </div>
      ) : (
        <Empty>
          No matched outcomes are available yet.
          Keep automatic monitoring running
          beyond the 24-hour forecast horizon.
        </Empty>
      )}

      <p className="small-note">
        These operational metrics are separate
        from the original historical test metrics.
        A negative improvement means persistence
        performed better. Small or incomplete
        matched samples may not represent overall
        model performance.
      </p>

    </Panel>
  );
}


// ==================================================
// 9. MONITORING RELIABILITY
// ==================================================

function MonitoringAnalytics({ rows }) {
  const total = rows.reduce(
    (sum, row) => sum + row.total,
    0
  );

  const successful = rows.reduce(
    (sum, row) =>
      sum + row.saved + row.reused,
    0
  );

  const failed = rows.reduce(
    (sum, row) => sum + row.error,
    0
  );

  return (
    <Panel
      title="Automatic monitoring reliability"
      sub="Recorded execution attempts during the selected UTC dates"
    >

      <Metrics
        items={[
          [
            "Total attempts",
            number(total, 0),
            "Worker execution records"
          ],
          [
            "Successful attempts",
            number(successful, 0),
            "Saved or reused"
          ],
          [
            "Failed attempts",
            number(failed, 0),
            "Recorded failures"
          ],
          [
            "Success rate",
            percent(
              total
                ? 100 * successful / total
                : null
            ),
            "Successful recorded attempts"
          ]
        ]}
      />

      {total > 0 && (
        <div className="analytics-chart">

          <ResponsiveContainer
            width="100%"
            height={280}
          >

            <BarChart data={rows}>

              <CartesianGrid
                strokeDasharray="3 3"
              />

              <XAxis
                dataKey="city"
                tick={{ fontSize: 11 }}
              />

              <YAxis allowDecimals={false} />

              <Tooltip />
              <Legend />

              <Bar
                dataKey="saved"
                name="Saved"
                stackId="attempts"
                fill="#39877c"
              />

              <Bar
                dataKey="reused"
                name="Reused"
                stackId="attempts"
                fill="#94a3b8"
              />

              <Bar
                dataKey="error"
                name="Failed"
                stackId="attempts"
                fill="#db6261"
              />

            </BarChart>

          </ResponsiveContainer>

        </div>
      )}

      <div className="table-wrap">

        <table>

          <thead>
            <tr>
              <th>City</th>
              <th>Attempts</th>
              <th>Saved</th>
              <th>Reused</th>
              <th>Failed</th>
              <th>Success rate</th>
            </tr>
          </thead>

          <tbody>

            {rows.map(row => (
              <tr key={row.city}>
                <td>{row.city}</td>
                <td>{row.total}</td>
                <td>{row.saved}</td>
                <td>{row.reused}</td>
                <td>{row.error}</td>
                <td>
                  {percent(row.success_rate)}
                </td>
              </tr>
            ))}

          </tbody>

        </table>

      </div>

      <p className="small-note">
        This section includes all model versions
        because execution logs record worker attempts.
        The success rate is not an uptime percentage;
        periods when the worker was offline may not
        have any execution records.
      </p>

    </Panel>
  );
}


// ==================================================
// 10. TREESHAP MODEL EXPLAINABILITY
// ==================================================

function Explanation({ report, error, version }) {
  if (error) {
    return (
      <Panel title="Model explainability">

        <Empty>{error}</Empty>

        <p className="small-note">
          Generate the report using:
          {" "}
          python -m app.explain_temporal
        </p>

      </Panel>
    );
  }

  if (!report) {
    return (
      <Panel title="Model explainability">
        <Empty>
          Loading historical TreeSHAP report…
        </Empty>
      </Panel>
    );
  }

  if (
    version
    && report.model_version !== version
  ) {
    return (
      <Panel title="Model explainability">
        <Empty>
          The available TreeSHAP report belongs
          to a different model version.
        </Empty>
      </Panel>
    );
  }

  const importance = report.importance.slice(
    0,
    15
  );

  return (
    <Panel
      title="Advanced model explainability"
      sub="Native XGBoost TreeSHAP · top 15 historical feature contributions"
    >

      <Metrics
        items={[
          [
            "Model features",
            report.feature_count,
            "Explained features"
          ],
          [
            "Historical samples",
            report.sample_count,
            "Explanation dataset"
          ],
          [
            "Blend weight",
            number(report.blend_weight, 3),
            "Residual correction"
          ],
          [
            "Method",
            "TreeSHAP",
            "Feature contribution analysis"
          ]
        ]}
      />

      <div className="analytics-chart">

        <ResponsiveContainer
          width="100%"
          height={440}
        >

          <BarChart
            data={importance}
            layout="vertical"
            margin={{
              left: 12,
              right: 20
            }}
          >

            <CartesianGrid horizontal={false} />

            <XAxis
              type="number"
              tick={{ fontSize: 11 }}
            />

            <YAxis
              type="category"
              dataKey="feature"
              width={140}
              tick={{ fontSize: 10 }}
            />

            <Tooltip
              formatter={value =>
                number(value, 4)
              }
            />

            <Bar
              dataKey="mean_abs_shap"
              name="Mean absolute SHAP contribution"
              fill="#39877c"
              radius={[0, 4, 4, 0]}
            />

          </BarChart>

        </ResponsiveContainer>

      </div>

      <div className="table-wrap">

        <table>

          <thead>
            <tr>
              <th>Rank</th>
              <th>Feature</th>
              <th>Mean absolute contribution</th>
            </tr>
          </thead>

          <tbody>

            {importance.map((row, index) => (
              <tr key={row.feature}>

                <td>{index + 1}</td>

                <td>{row.feature}</td>

                <td>
                  {number(row.mean_abs_shap, 4)}
                </td>

              </tr>
            ))}

          </tbody>

        </table>

      </div>

      <div className="context-row">
        <span>Historical sample start</span>
        <strong>{stamp(report.sample_start)}</strong>
      </div>

      <div className="context-row">
        <span>Historical sample end</span>
        <strong>{stamp(report.sample_end)}</strong>
      </div>

      <div className="context-row">
        <span>Additivity verification error</span>

        <strong>
          {report.additivity_max_error.toExponential(3)}
        </strong>
      </div>

      <p className="small-note">
        {report.note}
        {" "}
        This explanation is based on a fixed
        historical sample and does not change
        with the operational date or city filters.
      </p>

    </Panel>
  );
}


// ==================================================
// 11. MAIN ADVANCED ANALYTICS PAGE
// ==================================================

export default function AnalyticsWorkspace() {
  const [draft, setDraft] = useState(() => ({
    ...period(30),
    city: "all",
    version: "current"
  }));

  const [applied, setApplied] = useState({
    ...draft
  });

  const [versions, setVersions] =
    useState(null);

  const [versionError, setVersionError] =
    useState("");

  const [data, setData] =
    useState(null);

  const [busy, setBusy] =
    useState(true);

  const [error, setError] =
    useState("");

  const [explanation, setExplanation] =
    useState(null);

  const [explanationError, setExplanationError] =
    useState("");


  // Retrieve available model versions
  // and the precomputed SHAP report.

  useEffect(() => {
    const controller = new AbortController();

    read("/versions", controller.signal)
      .then(setVersions)
      .catch(err => {
        if (!controller.signal.aborted) {
          setVersionError(err.message);
        }
      });

    read("/explanation", controller.signal)
      .then(setExplanation)
      .catch(err => {
        if (!controller.signal.aborted) {
          setExplanationError(err.message);
        }
      });

    return () => controller.abort();

  }, []);


  // Load analytics whenever filters are applied.

  useEffect(() => {
    let active = true;

    const controller = new AbortController();

    setBusy(true);
    setData(null);
    setError("");

    read(
      "/summary?" + queryString(applied),
      controller.signal
    )
      .then(result => {
        if (active) {
          setData(result);
        }
      })
      .catch(err => {
        if (active) {
          setError(err.message);
        }
      })
      .finally(() => {
        if (active) {
          setBusy(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };

  }, [applied]);


  function selectPeriod(days) {
    const next = {
      ...draft,
      ...period(days)
    };

    setDraft(next);

    setApplied(next);
  }


  function update(key, value) {
    setDraft(previous => ({
      ...previous,
      [key]: value
    }));
  }


  function applyFilters(event) {
    event.preventDefault();

    setApplied({
      ...draft
    });
  }


  const exportUrl = data

    ? `${BASE}/api/analytics/export?`
      + queryString({
          ...applied,
          version: data.model_version
        })

    : "";


  const averagePollutants =
    data?.summary?.pollutants || {};


  return (
    <div className="analytics-workspace">

      <Notice>
        <strong>
          AirSense analytical intelligence.
        </strong>

        {" "}Statistics are derived from stored
        experimental AQI proxy forecasts.
        They are not official CPCB measurements
        or health advisories.
      </Notice>


      {/* ANALYTICS FILTERS */}

      <Panel
        title="Analytics configuration"
        sub="Select up to 90 inclusive UTC calendar days"
        className="analytics-controls"
      >

        <div className="analytics-presets">

          <button
            type="button"
            className="secondary"
            onClick={() => selectPeriod(7)}
          >
            <CalendarDays size={15} />
            Last 7 days
          </button>

          <button
            type="button"
            className="secondary"
            onClick={() => selectPeriod(30)}
          >
            Last 30 days
          </button>

          <button
            type="button"
            className="secondary"
            onClick={() => selectPeriod(90)}
          >
            Last 90 days
          </button>

        </div>

        <form onSubmit={applyFilters}>

          <div className="analytics-filter-grid">

            <label className="field">

              Start date (UTC)

              <input
                type="date"
                required
                value={draft.start}
                max={draft.end}
                onChange={event =>
                  update("start", event.target.value)
                }
              />

            </label>

            <label className="field">

              End date (UTC)

              <input
                type="date"
                required
                min={draft.start}
                max={period(1).end}
                value={draft.end}
                onChange={event =>
                  update("end", event.target.value)
                }
              />

            </label>

            <label className="field">

              City

              <select
                className="geo-select"
                value={draft.city}
                onChange={event =>
                  update("city", event.target.value)
                }
              >
                <option value="all">
                  All six cities
                </option>

                {CITIES.map(city => (
                  <option
                    key={city}
                    value={city}
                  >
                    {city}
                  </option>
                ))}

              </select>

            </label>

            <label className="field">

              Model version

              <select
                className="geo-select"
                value={draft.version}
                onChange={event =>
                  update(
                    "version",
                    event.target.value
                  )
                }
              >

                <option value="current">
                  Current trained model
                </option>

                {(versions?.versions || [])
                  .filter(
                    version =>
                      version !== versions.current
                  )
                  .map(version => (
                    <option
                      key={version}
                      value={version}
                    >
                      {version.slice(0, 16)}
                    </option>
                  ))}

              </select>

            </label>

          </div>

          <button
            className="primary"
            disabled={busy}
          >
            <Activity size={17} />

            {busy
              ? "Loading analytics…"
              : "Apply analytics filters"}
          </button>

        </form>

        <ErrorMessage message={versionError} />

      </Panel>


      {/* STATUS AND ERROR HANDLING */}

      <ErrorMessage message={error} />

      {busy && (
        <div className="panel">

          <Empty>
            Retrieving saved records from PostgreSQL…
          </Empty>

        </div>
      )}

      {!busy && !data && (
        <Panel title="Analytics unavailable">

          <Empty>
            Check the date range and backend connection.
          </Empty>

        </Panel>
      )}


      {/* ANALYTICS REPORT */}

      {data && (
        <>

          <div className="analytics-report-heading">

            <div>

              <h2>AirSense analytical report</h2>

              <p>
                {applied.city === "all"
                  ? "All six cities"
                  : applied.city}
                {" · "}
                {applied.start}
                {" to "}
                {applied.end}
                {" (UTC)"}
              </p>

              <p>
                Model version:
                {" "}
                {data.model_version.slice(0, 16)}
                {" · Generated: "}
                {stamp(data.generated_at)}
              </p>

            </div>

            <div className="analytics-actions">

              <button
                type="button"
                className="secondary"
                onClick={() =>
                  setApplied({
                    ...applied
                  })
                }
              >
                <RefreshCw size={16} />
                Refresh
              </button>

              <a
                className="secondary"
                href={exportUrl}
              >
                <Download size={16} />
                Export CSV
              </a>

              <button
                type="button"
                className="secondary"
                onClick={() => window.print()}
              >
                <Printer size={16} />
                Print / Save PDF
              </button>

            </div>

          </div>


          {/* STATISTICAL SUMMARY */}

          <Metrics
            items={[
              [
                "Forecast records",
                number(data.summary.count, 0),
                "Saved valid predictions"
              ],
              [
                "Average forecast",
                number(data.summary.predicted),
                "Mean predicted AQI proxy"
              ],
              [
                "Maximum forecast",
                number(data.summary.maximum),
                "Highest saved prediction"
              ],
              [
                "Forecast alerts",
                number(data.summary.alerts, 0),
                "Predicted AQI proxy ≥ 201"
              ]
            ]}
          />


          {/* AQI AND POLLUTANT TRENDS */}

          <AQITrend daily={data.daily} />

          <PollutantTrend daily={data.daily} />


          {/* AVERAGE POLLUTANT LEVELS */}

          <Panel
            title="Average pollutant concentrations"
            sub="Stored forecast inputs · µg/m³"
          >

            <div className="geo-measurements">

              {POLLUTANTS.map(([key, label]) => (
                <div
                  className="pollutant"
                  key={key}
                >

                  <span>{label}</span>

                  <strong>
                    {number(averagePollutants[key])}
                  </strong>

                  <small>µg/m³</small>

                </div>
              ))}

            </div>

          </Panel>


          {/* MULTI-CITY ANALYSIS */}

          <CityAnalytics cities={data.cities} />


          {/* OPERATIONAL EVALUATION */}

          <Evaluation
            result={data.evaluation}
            daily={data.daily}
          />


          {/* WORKER PERFORMANCE */}

          <MonitoringAnalytics
            rows={data.monitoring}
          />


          {/* MODEL EXPLAINABILITY */}

          <Explanation
            report={explanation}
            error={explanationError}
            version={data.model_version}
          />

          <p className="small-note">
            CSV exports contain individual
            forecast records, input pollutant
            concentrations, matched AQI proxy
            outcomes and absolute errors.
            Newly stored records may appear
            if data changes before the export.
          </p>

        </>
      )}

    </div>
  );
}