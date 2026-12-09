import React, { useEffect, useState } from 'react';
import { MapContainer, TileLayer, CircleMarker, Popup } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import './cpcb.css';

const cities = ['Hyderabad', 'Delhi', 'Mumbai', 'Bengaluru', 'Chennai', 'Kolkata'];
const source = 'https://data.gov.in/resource/real-time-air-quality-index-various-locations';
const official = 'https://airquality.cpcb.gov.in/';
const fmt = t => t ? new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' }).format(new Date(t)) + ' IST' : '—';
const val = v => typeof v === 'number' && Number.isFinite(v) ? v.toLocaleString('en-IN', {maximumFractionDigits: 3}) : '—';
const keys = { 'PM2.5':'pm25', PM10:'pm10', NO2:'no2', SO2:'so2', CO:'co', O3:'o3' };
async function request(path, signal) {
  const r = await fetch(`${import.meta.env.VITE_API_BASE || ''}/api${path}`, { signal, cache:'no-store', credentials:'same-origin' });
  if (!r.ok) throw new Error(`Request failed (HTTP ${r.status})`);
  return r.json();
}
function Table({ rows, history = false }) {
  return <div className="cpcb-table"><table><thead><tr>{!history && <th scope="col">Pollutant</th>}<th scope="col">Reported average</th><th scope="col">Unit</th><th scope="col">Minimum</th><th scope="col">Maximum</th><th scope="col">Provider update (IST)</th><th scope="col">Quality</th>{!history && <th scope="col">Freshness</th>}</tr></thead><tbody>
    {rows.map(r => <tr key={`${r.station_id}-${r.pollutant}-${r.observed_at}`}>
      {!history && <th scope="row">{r.pollutant}</th>}<td>{val(r.average)}</td><td>{r.unit || 'Unverified'}</td><td>{val(r.minimum)}</td><td>{val(r.maximum)}</td><td>{fmt(r.observed_at)}</td><td>{r.quality}</td>{!history && <td>{r.freshness}</td>}
    </tr>)}
  </tbody></table></div>;
}
export default function CpcbWorkspace() {
  const [city, setCity] = useState('Hyderabad');
  const [snapshot, setSnapshot] = useState(null);
  const [station, setStation] = useState('');
  const [pollutant, setPollutant] = useState('PM2.5');
  const [history, setHistory] = useState(null);
  const [comparison, setComparison] = useState(null);
  const [compareRequested, setCompareRequested] = useState(false);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [historyError, setHistoryError] = useState('');
  const [compareError, setCompareError] = useState('');
  useEffect(() => {
    const ac = new AbortController();
    setError(''); setSnapshot(null); setStation(''); setHistory(null);
    request(`/cpcb/latest?city=${encodeURIComponent(city)}`, ac.signal).then(data => {
      if (ac.signal.aborted) return;
      setSnapshot(data); setStation(data.records?.[0]?.station_id || '');
    }).catch(e => { if (!ac.signal.aborted) setError(e.message); });
    return () => ac.abort();
  }, [city, revision]);
  useEffect(() => {
    const ac = new AbortController(); setHistory(null); setHistoryError('');
    if (station) request(`/cpcb/history?city=${encodeURIComponent(city)}&station_id=${station}&pollutant=${encodeURIComponent(pollutant)}`, ac.signal)
      .then(data => { if (!ac.signal.aborted) setHistory(data.records); }).catch(e => { if (!ac.signal.aborted) setHistoryError(e.message); });
    return () => ac.abort();
  }, [city, station, pollutant, revision]);
  useEffect(() => {
    const ac = new AbortController(); setComparison(null); setCompareError('');
    if (compareRequested) request(`/observations?city=${encodeURIComponent(city + ',IN')}`, ac.signal)
      .then(data => { if (!ac.signal.aborted) setComparison(data); }).catch(e => { if (!ac.signal.aborted) setCompareError(e.message); });
    return () => ac.abort();
  }, [city, compareRequested, revision]);
  const rows = snapshot?.city === city ? snapshot.records || [] : [];
  const stations = [...new Map(rows.map(r => [r.station_id, r])).values()];
  const selected = rows.filter(r => r.station_id === station);
  const points = [...new Map(rows.filter(r => Number.isFinite(r.latitude) && Number.isFinite(r.longitude)).map(r => [r.station_id,r])).values()];
  return <div className="cpcb-workspace">
    <section className="panel cpcb-panel">
      <h2>CPCB ground-station observations</h2>
      <p>Government-published pollutant records via the OGD platform. Not an overall official AQI, city-wide measurement or forecast. Averaging periods are not verified by this feed.</p>
      <p><a href={source} target="_blank" rel="noreferrer">Data source (CPCB / data.gov.in)</a> · <a href={official} target="_blank" rel="noreferrer">Official CPCB AQI portal</a></p>
      <div className="cpcb-controls"><label>Collection city<select value={city} onChange={e => {setCity(e.target.value);setStation('');setSnapshot(null);setCompareRequested(false);setComparison(null);}}>{cities.map(c => <option key={c}>{c}</option>)}</select></label>
      <button className="secondary" type="button" onClick={() => setRevision(n => n+1)}>Refresh saved records</button></div>
      <div role="status">{error || (!snapshot ? 'Loading saved records…' : snapshot.status === 'not-configured' ? 'CPCB storage is not configured.' : snapshot.status === 'no-snapshot' ? 'No collection has completed for this city.' : `${stations.length} stations · ${rows.length} pollutant records · ${rows.filter(r => r.freshness === 'recent').length} recent (≤6 hours) · ${snapshot.rejected} rejected · collected ${fmt(snapshot.fetched_at)}`)}</div>
      <p>Recent means only that the provider update timestamp is recent; it does not certify instrument quality. Missing or unverified units are never assumed. Older records remain explicitly marked stale.</p>
    </section>
    {stations.length > 0 && <><section className="panel cpcb-panel">
      <h2>Station details</h2><label>Monitoring station<select value={station} onChange={e => setStation(e.target.value)}>{stations.map(s => <option key={s.station_id} value={s.station_id}>{s.station} — {s.state}</option>)}</select></label>
      <Table rows={selected}/>
      <p>Values with missing units are shown only as raw reported numbers. They must not be used to calculate AQI or compare concentrations.</p>
    </section>
    <section className="panel cpcb-panel"><h2>Ground-station map</h2>
      {points.length ? <MapContainer key={city} center={[points[0].latitude,points[0].longitude]} zoom={9} className="geo-map" scrollWheelZoom={false}>
        <TileLayer attribution='&copy; OpenStreetMap contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
        {points.map(p => <CircleMarker key={p.station_id} center={[p.latitude,p.longitude]} radius={7} pathOptions={{color:'#16877e'}} eventHandlers={{click:()=>setStation(p.station_id)}}><Popup>{p.station}<br/>Provider coordinates</Popup></CircleMarker>)}
      </MapContainer> : <p>No usable station coordinates in the provider response. No approximate or fabricated markers are displayed.</p>}
      <p>{points.length} of {stations.length} stations have usable provider coordinates. Map markers denote station locations, not AQI or exposure.</p>
    </section>
    <section className="panel cpcb-panel"><h2>Collected history</h2><label>Pollutant<select value={pollutant} onChange={e=>setPollutant(e.target.value)}>{['PM2.5','PM10','NO2','SO2','CO','O3','NH3','PB'].map(p=><option key={p}>{p}</option>)}</select></label>
      {historyError ? <p role="alert">{historyError}</p> : history === null ? <p>Loading history…</p> : history.length ? <Table rows={history} history/> : <p>No collected records for this station and pollutant.</p>}
      <p>Up to 72 hours of locally collected provider records, capped by storage limits. Not an official historical archive or hourly sample series.</p>
    </section>
    <section className="panel cpcb-panel"><h2>Provider comparison</h2><p>Station observations versus the existing OpenWeather city model estimates. Different locations, timestamps and averaging periods prevent direct equivalence.</p>
      <button type="button" className="secondary" onClick={()=>{ if(compareRequested) setRevision(n=>n+1); else setCompareRequested(true); }}>Load OpenWeather comparison</button>
      {compareError && <p role="alert">{compareError}</p>}
      {compareRequested && !comparison && !compareError && <p>Loading comparison…</p>}
      {comparison && <><p>OpenWeather source: {comparison.source} · {comparison.cache_status || 'cache status unavailable'} · {fmt(comparison.observed_at)}</p>{comparison.source !== 'openweather' ? <p>Simulated readings are not compared to official station data.</p> : <div className="cpcb-table"><table><thead><tr><th>Pollutant</th><th>CPCB station reported average (µg/m³)</th><th>OpenWeather (µg/m³)</th></tr></thead><tbody>{selected.filter(r=>keys[r.pollutant]).map(r=><tr key={r.pollutant}><th scope="row">{r.pollutant}</th><td>{r.quality === 'reported' && r.freshness === 'recent' ? val(r.average*(r.unit==='mg/m³'?1000:1)) : 'Not comparable'}</td><td>{val(comparison.measurements?.[keys[r.pollutant]])}</td></tr>)}</tbody></table></div>}</>}
    </section></>}
  </div>;
}
