
import React, {
  useEffect,
  useRef,
  useState
} from "react";

import {
  MapContainer,
  useMap,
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
import { CITIES, LAYERS, BANDS, UNKNOWN_COLOR, POLLUTANT_COLOR, MAP_REFRESH_MS, HISTORY_LIMIT, isAqiLayer, layerValue, forecastState, eligibleValue, colorFor, proportionalRadius, comparisonRows, timelineRecords, nearestCity } from "./geoIntelligence.js";


// ================================================
// 1. CONFIGURATION
// ================================================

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

        if (!Array.isArray(data?.items)) throw new Error("Invalid forecast history response");
        if (data.items[0] && data.items[0].city !== city.name) throw new Error("Mismatched city record");
        return {
          ...city,
          forecast: data.items[0] || null,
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

function usePolling(loader, interval = REFRESH_INTERVAL) {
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

      if (document.hidden && interval === MAP_REFRESH_MS) {
        setBusy(false);
        timer = setTimeout(refresh, interval);
        return;
      }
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
            interval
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

  }, [loader, revision, interval]);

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
  refresh,
  interval = REFRESH_INTERVAL
}) {
  return (
    <div className="geo-toolbar">
      <div className="geo-update">
        <Clock3 size={16} />

        <span>
          Last refresh: {formatDate(updated)}
          {" · "}Auto-refresh every {interval / 60000} minute{interval === 60000 ? "" : "s"}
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
  const {data, busy, error, updated, refresh} = usePolling(loadMapData, MAP_REFRESH_MS);
  const [selectedCity, setSelectedCity] = useState("Hyderabad");
  const [layerKey, setLayerKey] = useState("predicted_aqi");
  const [proportional, setProportional] = useState(true);
  const [showUnavailable, setShowUnavailable] = useState(true);
  const [comparison, setComparison] = useState(CITIES.map(city => city.name));
  const [tileError, setTileError] = useState(false);
  const [focus, setFocus] = useState({city: null, sequence: 0});
  const [locationMessage, setLocationMessage] = useState("");
  const [locating, setLocating] = useState(false);
  const mounted = useRef(false);
  const locationRequest = useRef(0);
  useEffect(() => {
    mounted.current = true;
    return () => {mounted.current = false; locationRequest.current += 1;};
  }, []);
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const timer = setInterval(tick, 30000);
    document.addEventListener("visibilitychange",tick);
    return () => {clearInterval(timer);document.removeEventListener("visibilitychange",tick);};
  },[]);
  const viewNow = Math.max(now, Date.now());
  const rows = data || CITIES.map(city => ({...city, forecast:null, error:""}));
  const layer = LAYERS.find(item => item.key === layerKey);
  const all = comparisonRows(rows, layerKey, CITIES.map(city => city.name), viewNow);
  const max = isAqiLayer(layerKey) ? 500 : Math.max(0, ...all.map(row => row.value ?? 0));
  const freshCount = rows.filter(row => forecastState(row, viewNow) === "fresh").length;
  const available = all.filter(row => row.value !== null);
  const compared = comparisonRows(rows, layerKey, comparison, viewNow);
  const chartData = compared.filter(row => row.value !== null);
  const selected = rows.find(row => row.name === selectedCity);
  const selectedState = forecastState(selected, viewNow);
  const selectedForecast = selected?.forecast;
  const selectedValue = eligibleValue(selected, layerKey, viewNow);
  function selectCity(city, move = false) {
    setSelectedCity(city);
    if (move) setFocus(old => ({city, sequence:old.sequence+1}));
  }
  function resetMap() {setFocus(old => ({city:null, sequence:old.sequence+1}));}
  function locate() {
    if (!navigator.geolocation || !window.isSecureContext) {
      setLocationMessage("Location is unavailable. Use a supported city selector (HTTPS or localhost is required)."); return;
    }
    setLocating(true); setLocationMessage("Requesting approximate location…");
    const request = ++locationRequest.current;
    const isCurrent = () => mounted.current && locationRequest.current === request;
    const failed = () => {
      if (!isCurrent()) return;
      setLocating(false); setLocationMessage("Location permission denied or unavailable. Select a city manually.");
    };
    try {
      navigator.geolocation.getCurrentPosition(position => {
        if (!isCurrent()) return;
        setLocating(false);
        const match = nearestCity(position.coords.latitude, position.coords.longitude);
        if (!match) {setLocationMessage("Location could not be matched. Select a city manually."); return;}
        selectCity(match.name, true);
        setLocationMessage(`Nearest supported city: ${match.name} (about ${Math.round(match.distanceKm)} km away). This is not a local air-quality reading.`);
      }, failed, {enableHighAccuracy:false, timeout:10000, maximumAge:0});
    } catch {failed();}
  }
  function cancelLocation() {locationRequest.current += 1; setLocating(false); setLocationMessage("Location selection cancelled.");}
  return (
    <div className="geo-workspace geo-v24">
      <GeoNotice><strong>City-level environmental intelligence.</strong> All layers use saved model records, not live station readings. Pollutants are stored inputs, not future pollutant predictions. Locations are approximate city centers, and no values are interpolated between cities.</GeoNotice>
      <GeoError message={error ? `${error}. Previously loaded records may be outdated.` : ""}/>
      {rows.some(row => row.error) && <GeoNotice>Some city requests failed. Missing or stale values are not ranked as current conditions.</GeoNotice>}
      <RefreshBar busy={busy} updated={updated} refresh={refresh} interval={MAP_REFRESH_MS}/>
      <div className="metric-grid">
        <MetricCard label="Supported cities" value={CITIES.length} description="Trained locations"/>
        <MetricCard label="Recent forecasts" value={`${freshCount}/6`} description="Input age ≤6 hours, target in future"/>
        <MetricCard label="Layer coverage" value={`${available.length}/6`} description="Usable values in selected layer"/>
        <MetricCard label="Highest layer value" value={available.length ? formatNumber(available[0].value) : "—"} description={available.length ? `${available[0].city} · ${layer.unit}` : "No usable values"}/>
      </div>
      <section className="panel">
        <div className="panel-head"><div><h2>India pollution map</h2><p>Explore saved city-level measurements and AQI proxy forecasts.</p></div><MapPin size={24}/></div>
        <div className="geo-controls-v24">
          <label className="field">Map layer<select className="geo-select" value={layerKey} onChange={e => setLayerKey(e.target.value)}>{LAYERS.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}</select></label>
          <label className="field">Marker size<select className="geo-select" value={proportional ? "relative" : "fixed"} onChange={e => setProportional(e.target.value === "relative")}><option value="relative">Proportional intensity</option><option value="fixed">Uniform size</option></select></label>
          <label className="field">Explore city<select className="geo-select" value={selectedCity} onChange={e => selectCity(e.target.value, true)}>{CITIES.map(city => <option key={city.name}>{city.name}</option>)}</select></label>
        </div>
        <div className="geo-toolbar">
          <label className="geo-checkbox"><input type="checkbox" checked={showUnavailable} onChange={e => setShowUnavailable(e.target.checked)}/>Show stale / missing / unavailable</label>
          <div className="geo-actions-v24"><button className="secondary" onClick={resetMap}>Reset map</button><button className="secondary" onClick={locate} disabled={locating}><MapPin size={16}/>{locating ? "Locating…" : "Find nearest supported city"}</button>{locating && <button className="secondary" onClick={cancelLocation}>Cancel</button>}</div>
        </div>
        <p className="small-note">Location is optional. Coordinates are used in your browser to choose a supported city; AirSense does not send or store your coordinates. The map loads third-party basemap tiles.</p>
        <p role="status" className="geo-muted">{locationMessage}</p>
        {tileError && <GeoNotice>Some basemap tiles could not load. The comparison table and city details remain available.</GeoNotice>}
        <MapContainer center={[22.5,80.5]} zoom={5} minZoom={3} maxZoom={12} scrollWheelZoom={false} className="geo-map geo-map-v24" preferCanvas={false}>
          <MapFocus focus={focus}/>
          <TileLayer url={TILE_URL} attribution={TILE_ATTRIBUTION} maxZoom={12} eventHandlers={{tileerror:() => setTileError(true)}}/>
          {rows.map(row => {
            const state = forecastState(row, viewNow);
            const value = eligibleValue(row, layerKey, viewNow);
            if (value === null && !showUnavailable) return null;
            const color = value === null ? UNKNOWN_COLOR : isAqiLayer(layerKey) ? colorFor(value) : POLLUTANT_COLOR;
            const displayState = state === "fresh" && value === null ? "unavailable" : state;
            return <CircleMarker key={row.name} center={row.position} radius={value === null ? 9 : proportional ? proportionalRadius(value,max) : 15}
              pathOptions={{color:selectedCity === row.name ? "#17313a" : "#ffffff", weight:selectedCity === row.name ? 4 : 2, fillColor:color, fillOpacity:.82, dashArray:value === null ? "4 3" : undefined}}
              eventHandlers={{click:() => selectCity(row.name)}}>
              <MapTooltip direction="top"><strong>{row.name} · {value === null ? displayState : `${formatNumber(value)} ${layer.unit}`}</strong></MapTooltip>
              <Popup><div className="geo-popup"><h3>{row.name}</h3><StatusLabel state={displayState}/><p>{layer.label}: <strong>{value === null ? "—" : `${formatNumber(value)} ${layer.unit}`}</strong></p><p>Input time: {formatDate(row.forecast?.observed_at)}</p><p>Forecast target: {formatDate(row.forecast?.target_at)}</p><p>Saved AQI proxy: {formatNumber(row.forecast?.predicted_aqi)}</p></div></Popup>
            </CircleMarker>;
          })}
        </MapContainer>
        <div className="geo-legend">
          {isAqiLayer(layerKey) ? BANDS.map(([name,min,end,color], i) => <div key={name}><i style={{background:color}}/>{name} ({i===0 ? `${min}–${end}` : `>${min-1}–${end}`})</div>) : <div><i style={{background:POLLUTANT_COLOR}}/>{layer.label} · {layer.unit} · no health thresholds applied</div>}
          <div><i style={{background:UNKNOWN_COLOR}}/>No usable recent value</div>
        </div>
        <p className="small-note">{proportional ? `Circle area increases with the selected value (reference: ${formatNumber(max)} ${layer.unit}; minimum visible size). This is a relative city-symbol view, not a pollution heatmap or affected-area estimate.` : "All usable city markers use the same size."} <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noreferrer">Report a map issue</a></p>
      </section>
      <section className="panel">
        <div className="panel-head"><div><h2>Compare cities</h2><p>{layer.label} · {layer.unit} · recent saved records only</p></div><Activity size={22}/></div>
        <fieldset className="geo-compare-v24"><legend>Choose comparison cities</legend>{CITIES.map(city => <label className="geo-checkbox" key={city.name}><input type="checkbox" checked={comparison.includes(city.name)} onChange={e => setComparison(old => e.target.checked ? [...old,city.name] : old.filter(name => name !== city.name))}/>{city.name}</label>)}</fieldset>
        <div className="geo-actions-v24"><button className="secondary" onClick={() => setComparison(CITIES.map(city => city.name))}>Select all</button><button className="secondary" onClick={() => setComparison([])}>Clear selection</button></div>
        {chartData.length ? <div className="geo-chart-v24" aria-hidden="true"><ResponsiveContainer width="100%" height="100%"><BarChart data={chartData} margin={{top:10,right:12,left:5,bottom:10}}><CartesianGrid stroke="var(--line)" strokeDasharray="3 3"/><XAxis dataKey="city" tick={{fill:"var(--muted)",fontSize:11}} interval={0} angle={-30} textAnchor="end" height={65}/><YAxis tick={{fill:"var(--muted)",fontSize:11}} domain={isAqiLayer(layerKey)?[0,500]:[0,"auto"]}/><Tooltip formatter={(value,name) => [`${formatNumber(value)} ${layer.unit}`,name]}/>{layerKey === "predicted_aqi" && <Legend/>}{layerKey === "predicted_aqi" && <Bar dataKey="current" name="Input AQI proxy" fill="#94a3b8" radius={[4,4,0,0]} isAnimationActive={false}/>}<Bar dataKey="value" name={layer.label} fill="var(--chart-line)" radius={[4,4,0,0]} isAnimationActive={false}/></BarChart></ResponsiveContainer></div> : <div className="empty">No usable values for the selected cities.</div>}
        <div className="table-wrap" tabIndex={0} role="region" aria-label="City comparison table"><table><thead><tr><th>City</th><th>{layer.label}</th>{layerKey === "predicted_aqi" && <th>Input AQI proxy</th>}<th>Status</th><th>Input time</th><th>Forecast target</th></tr></thead><tbody>{compared.map(row => <tr key={row.city}><td><button className="secondary" onClick={() => selectCity(row.city,true)}>{row.city}</button></td><td>{row.value === null ? "—" : `${formatNumber(row.value)} ${layer.unit}`}</td>{layerKey === "predicted_aqi" && <td>{formatNumber(row.current)}</td>}<td><StatusLabel state={row.state === "fresh" && row.value === null ? "unavailable" : row.state}/></td><td>{formatDate(row.observed_at)}</td><td>{formatDate(row.target_at)}</td></tr>)}</tbody></table></div>
        <p className="small-note">Cities may have different input times. Rankings compare available stored values, not simultaneous station observations.</p>
      </section>
      <section className="panel">
        <div className="panel-head"><div><h2>{selectedCity} · latest saved record</h2><p>Selected city details · {layer.label}</p></div><StatusLabel state={selectedState}/></div>
        <div className="geo-aqi"><strong>{selectedValue === null ? "—" : formatNumber(selectedValue)}</strong><span>{layer.unit} · usable recent value</span></div>
        {selectedForecast ? <><div className="geo-details-v24">{[["Saved predicted AQI proxy",formatNumber(selectedForecast.predicted_aqi)],["Saved input AQI proxy",formatNumber(selectedForecast.current_aqi)],["Category",selectedForecast.category || "—"],["Input time",formatDate(selectedForecast.observed_at)],["Target time",formatDate(selectedForecast.target_at)],["Model version",selectedForecast.model_version?.slice(0,12) || "—"],["Algorithm",selectedForecast.algorithm || "—"],["Feature count",selectedForecast.feature_count ?? "—"]].map(([label,value]) => <div key={label} className="context-row"><span>{label}</span><strong>{value}</strong></div>)}</div><p className="small-note">{selectedState !== "fresh" ? "Historical context only. This record is not a usable recent forecast." : "Stored model inputs may differ from present conditions."}</p><div className="geo-measurements">{LAYERS.filter(item=>!isAqiLayer(item.key)).map(item=><div className="pollutant" key={item.key}><span>{item.label}</span><strong>{formatNumber(layerValue(selectedForecast,item.key))}</strong><small>{item.unit} · saved input</small></div>)}</div></> : <div className="empty">No saved record is available for this city.</div>}
      </section>
      <TimelineExplorer city={selectedCity}/>
    </div>
  );
}

function MapFocus({focus}) {
  const map = useMap();
  useEffect(() => {
    if (!focus.sequence) return;
    const city = CITIES.find(item => item.name === focus.city);
    if (city) map.setView(city.position,6,{animate:false});
    else map.fitBounds(CITIES.map(item=>item.position),{padding:[25,25],animate:false,maxZoom:5});
  }, [map,focus]);
  useEffect(() => {
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => map.invalidateSize({pan:false}));
    observer.observe(map.getContainer());
    return () => observer.disconnect();
  },[map]);
  return null;
}

function TimelineExplorer({city}) {
  const [result,setResult] = useState(null);
  const [revision,setRevision] = useState(0);
  const [selection,setSelection] = useState(null);
  const [timelineLayer,setTimelineLayer] = useState("predicted_aqi");
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    setResult({city,revision,busy:true,records:[],error:""});
    setSelection(null);
    readApi(`/temporal/history?limit=${HISTORY_LIMIT}&city=${encodeURIComponent(city)}`,controller.signal).then(data=> {
      if (!Array.isArray(data?.items)) throw new Error("Invalid forecast history response");
      if (active) setResult({city,revision,busy:false,records:timelineRecords(data.items,city),error:""});
    }).catch(err=> {
      if (active && !controller.signal.aborted) setResult({city,revision,busy:false,records:[],error:err.message});
    });
    return () => {active=false;controller.abort();};
  },[city,revision]);
  const current = result?.city === city && result?.revision === revision ? result : null;
  const records = current?.records || [];
  const selected = selection && selection.city === city && selection.revision === revision ? Math.min(selection.index,records.length-1) : records.length-1;
  const record = records[selected];
  const layer = LAYERS.find(item=>item.key === timelineLayer);
  return <section className="panel">
    <div className="panel-head"><div><h2>{city} · forecast record timeline</h2><p>Up to 24 distinct stored input times, oldest to newest. Not a 24-step future forecast.</p></div><Clock3 size={22}/></div>
    <div className="geo-toolbar"><label className="field">Timeline metric<select className="geo-select" value={timelineLayer} onChange={e=>setTimelineLayer(e.target.value)}>{LAYERS.map(item=><option key={item.key} value={item.key}>{item.label}</option>)}</select></label><button className="secondary" disabled={!current || current.busy} onClick={()=>setRevision(old=>old+1)}><RefreshCw size={16}/>Reload history</button></div>
    <GeoError message={current?.error}/>
    {!current || current.busy ? <div className="empty" role="status">Loading saved records…</div> : !records.length ? <div className="empty">No valid saved records found.</div> : <>
      <label className="field geo-range-v24">Historical record {selected+1} of {records.length}<input type="range" min={0} max={records.length-1} step={1} value={selected} disabled={records.length===1} onChange={e=>setSelection({city,revision,index:Number(e.target.value)})} aria-valuetext={formatDate(record?.observed_at)}/></label>
      <div className="geo-toolbar"><button className="secondary" disabled={selected===0} onClick={()=>setSelection({city,revision,index:selected-1})}>Previous record</button><button className="secondary" disabled={selected===records.length-1} onClick={()=>setSelection({city,revision,index:selected+1})}>Next record</button></div>
      <div className="geo-details-v24" aria-live="polite"><div className="context-row"><span>{layer.label}</span><strong>{layerValue(record,timelineLayer) === null ? "—" : `${formatNumber(layerValue(record,timelineLayer))} ${layer.unit}`}</strong></div><div className="context-row"><span>Input time</span><strong>{formatDate(record.observed_at)}</strong></div><div className="context-row"><span>Forecast target</span><strong>{formatDate(record.target_at)}</strong></div><div className="context-row"><span>Record status</span><StatusLabel state={forecastState({forecast:record})}/></div><div className="context-row"><span>Model version</span><strong>{record.model_version?.slice(0,12) || "—"}</strong></div></div>
      <details className="geo-history-v24"><summary>View all returned timeline records</summary><div className="table-wrap" tabIndex={0} role="region" aria-label="Historical forecast records"><table><thead><tr><th>Input time</th><th>Target time</th><th>{layer.label}</th><th>Status</th></tr></thead><tbody>{records.map((item,index)=><tr key={`${item.id}-${item.observed_at}`}><td><button className="secondary" onClick={()=>setSelection({city,revision,index})}>{formatDate(item.observed_at)}</button></td><td>{formatDate(item.target_at)}</td><td>{layerValue(item,timelineLayer) === null ? "—" : `${formatNumber(layerValue(item,timelineLayer))} ${layer.unit}`}</td><td><StatusLabel state={forecastState({forecast:item})}/></td></tr>)}</tbody></table></div></details>
      <p className="small-note">Historical records may be expired or generated by different model versions. Missing cycles are not filled in. The latest record for each distinct input time is retained from the returned records.</p>
    </>}
  </section>;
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