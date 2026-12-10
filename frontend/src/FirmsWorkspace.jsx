import React,{useEffect,useRef,useState} from 'react';
import {MapContainer,TileLayer,Rectangle,CircleMarker,Popup} from 'react-leaflet';
import './firms.css';

const confidence={l:'Low',n:'Nominal',h:'High'};
const colors={l:'#8b8171',n:'#b66e37',h:'#a54135'};
const utc=value=>typeof value==='string'?value.replace('T',' ').replace('+00:00',' UTC'):'—';
async function get(path,signal){
  const res=await fetch(`${import.meta.env.VITE_API_BASE||''}/api/firms${path}`,{signal,credentials:'same-origin',cache:'no-store'});
  const data=await res.json().catch(()=>null);
  if(!res.ok)throw new Error(typeof data?.detail==='string'?data.detail:`HTTP ${res.status}`);
  return data;
}
export default function FirmsWorkspace(){
  const [config,setConfig]=useState(null),[region,setRegion]=useState('Hyderabad'),[result,setResult]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[filter,setFilter]=useState('all');
  const current=useRef(null);
  useEffect(()=>()=>current.current?.abort(),[]);
  function start(){current.current?.abort();const ac=new AbortController();current.current=ac;setBusy(true);setError('');return ac;}
  async function check(){const ac=start();setConfig(null);setResult(null);try{const data=await get('/status',ac.signal);if(!ac.signal.aborted)setConfig(data);}catch(e){if(!ac.signal.aborted)setError(e.message);}finally{if(!ac.signal.aborted)setBusy(false);}}
  function select(next){current.current?.abort();setRegion(next);setResult(null);setError('');setBusy(false);setFilter('all');}
  async function load(e){e.preventDefault();if(!config?.configured)return;const ac=start();setResult(null);setFilter('all');try{const data=await get(`/snapshot?region=${encodeURIComponent(region)}`,ac.signal);if(!ac.signal.aborted)setResult(data);}catch(e){if(!ac.signal.aborted)setError(e.message);}finally{if(!ac.signal.aborted)setBusy(false);}}
  const points=result?.detections?.filter(p=>filter==='all'||p.confidence===filter)||[];
  const bounds=result?[[result.bbox[1],result.bbox[0]],[result.bbox[3],result.bbox[2]]]:null;
  return <section className="panel firms-panel" aria-labelledby="firms-heading">
    <header className="firms-head"><div><h2 id="firms-heading">Fire and thermal anomalies</h2><p>NASA FIRMS · NOAA-20 VIIRS · Prepared regional snapshots</p></div><button className="secondary" type="button" onClick={check} disabled={busy}>{busy?'Checking / loading…':config?'Check availability again':'Check availability'}</button></header>
    <p>Explore returned satellite detection records across two completed UTC days. A hotspot is not necessarily a vegetation fire, and the data do not establish its contribution to local AQI.</p>
    {config&&!config.configured&&<p role="status" className="firms-notice">Fire snapshots are not enabled or storage is unavailable. Other AirSense services remain independent.</p>}
    {config?.configured&&<form onSubmit={load} className="firms-controls"><label>Prepared region<select value={region} onChange={e=>select(e.target.value)}>{config.regions.map(n=><option key={n}>{n}</option>)}</select></label><button className="primary" disabled={busy} type="submit">Load fire observations</button></form>}
    {error&&<p role="alert" className="error">{error}</p>}
    <p aria-live="polite">{busy?'Reading service status or prepared observations…':''}</p>
    {result&&<div className="firms-result">
      <div className="firms-summary"><div><span className="firms-label">Returned detection records</span><strong>{result.count}</strong><p>{result.region} · 1° × 1° area</p></div><div><span className="firms-label">UTC observation window</span><b>{result.from_date} to {result.to_date_exclusive} (exclusive)</b><p>Retrieved {utc(result.retrieved_at)}</p></div><div><span className="firms-label">Snapshot status</span><b>{result.cache_status==='stale-cache'?'Older snapshot':'Prepared snapshot'}</b><p>{Math.floor(result.cache_age_seconds/3600)} h since stored</p></div></div>
      <div className="firms-legend">{Object.entries(confidence).map(([key,label])=><span key={key}><i style={{background:colors[key]}}/>{label}: {result.confidence_counts[key]}</span>)}</div>
      <label className="firms-filter">Display confidence<select value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">All confidence classes</option>{Object.entries(confidence).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      {result.truncated&&<p role="status" className="firms-notice">Map and table contain only the latest {result.display_limit} records. Summary counts cover all returned validated records before the display limit; filters apply to displayed records only.</p>}
      {result.count===0&&<p className="firms-notice">The provider returned no detection records for this window. This does not establish that no fires occurred or that satellite coverage was complete.</p>}
      <MapContainer key={`${result.region}-${result.to_date_exclusive}`} bounds={bounds} scrollWheelZoom={false} className="firms-map"><TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/><Rectangle bounds={bounds} pathOptions={{color:'#597f63',fillOpacity:0.04}}/>{points.map(p=><CircleMarker key={`${p.acquired_at}-${p.latitude}-${p.longitude}`} center={[p.latitude,p.longitude]} radius={5} pathOptions={{color:colors[p.confidence],fillColor:colors[p.confidence],fillOpacity:.75,weight:1}}><Popup>{confidence[p.confidence]} confidence<br/>{utc(p.acquired_at)}<br/>FRP: {p.frp_mw??'Unavailable'} {p.frp_mw==null?'':'MW'}</Popup></CircleMarker>)}</MapContainer>
      <p>{points.length} displayed records · markers are detection centroids, not fire perimeters.</p>
      <div className="table-wrap"><table><thead><tr><th>Acquired (UTC)</th><th>Latitude</th><th>Longitude</th><th>Confidence</th><th>FRP (MW)</th><th>Day/night</th></tr></thead><tbody>{points.map(p=><tr key={`${p.acquired_at}-${p.latitude}-${p.longitude}`}><td>{utc(p.acquired_at)}</td><td>{p.latitude.toFixed(4)}</td><td>{p.longitude.toFixed(4)}</td><td>{confidence[p.confidence]}</td><td>{p.frp_mw??'—'}</td><td>{p.daynight==='D'?'Day':'Night'}</td></tr>)}{!points.length&&<tr><td colSpan={6}>No displayed detection records.</td></tr>}</tbody></table></div>
      <p>{result.note}</p>
    </div>}
    <p className="firms-source">Source: <a href="https://firms.modaps.eosdis.nasa.gov/" target="_blank" rel="noreferrer">NASA FIRMS</a> · <a href="https://firms.modaps.eosdis.nasa.gov/content/descriptions/FIRMS_VIIRS_Firehotspots.html" target="_blank" rel="noreferrer">VIIRS attributes and limitations</a>. No emergency guidance, smoke attribution or AQI conversion.</p>
  </section>;
}
