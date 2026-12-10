import React, {useEffect,useRef,useState} from 'react';
import {MapContainer,TileLayer,Popup,useMapEvents,useMap,CircleMarker} from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import './nationwide.css';
import OpenAQStations from './OpenAQStations';
const LABELS={pm2_5:'PM2.5',pm10:'PM10',carbon_monoxide:'CO',nitrogen_dioxide:'NO₂',sulphur_dioxide:'SO₂',ozone:'O₃'};
const date=t=>t?new Intl.DateTimeFormat('en-IN',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Kolkata'}).format(new Date(t))+' IST':'—';
const display=r=>r?.aqi!=null?String(r.aqi):r?.range?`${r.range[0]}–${r.range[1]}`:'Unavailable';
const fmt=x=>typeof x==='number'&&Number.isFinite(x)?x.toLocaleString('en-IN',{maximumFractionDigits:2}):'—';
const valid=(a,b)=>String(a).trim()!==''&&String(b).trim()!==''&&Number.isFinite(Number(a))&&Number.isFinite(Number(b))&&Number(a)>=6&&Number(a)<=38&&Number(b)>=67&&Number(b)<=98;
async function api(path,signal){
 const r=await fetch(`${import.meta.env.VITE_API_BASE||''}/api/nationwide${path}`,{signal,cache:'no-store',credentials:'same-origin'});
 if(!r.ok){const body=await r.json().catch(()=>null);throw new Error(typeof body?.detail==='string'?body.detail:`HTTP ${r.status}`);}
 return r.json();
}
function ClickMap({onPick,point}){
 const map=useMap();
 useMapEvents({click:e=>onPick(e.latlng.lat,e.latlng.lng)});
 useEffect(()=>{if(point)map.panTo(point);},[map,point?.[0],point?.[1]]);
 return null;
}
export default function NationwideWorkspace(){
 const [query,setQuery]=useState(''); const [places,setPlaces]=useState([]); const [searched,setSearched]=useState(false);
 const [lat,setLat]=useState('17.385'); const [lon,setLon]=useState('78.4867'); const [label,setLabel]=useState('Hyderabad');
 const [point,setPoint]=useState([17.385,78.4867]); const [data,setData]=useState(null); const [err,setErr]=useState(''); const [searchErr,setSearchErr]=useState(''); const [loc,setLoc]=useState('');
 const [service,setService]=useState(null); const [serviceBusy,setServiceBusy]=useState(false);
 const [busy,setBusy]=useState(false); const [searchBusy,setSearchBusy]=useState(false);
 const req=useRef(null), georeq=useRef(null), serviceReq=useRef(null), mounted=useRef(true);
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;req.current?.abort();georeq.current?.abort();serviceReq.current?.abort();};},[]);
 async function checkService(){serviceReq.current?.abort();const ac=new AbortController();serviceReq.current=ac;setServiceBusy(true);
  try{const d=await api('/status',ac.signal);if(!ac.signal.aborted)setService(d.configured?`Service storage ready · ${d.storage==='shared-postgresql'?'shared cloud cache':'local cache'}. Provider availability is checked when you calculate.`:'Service storage unavailable. Try again later.');}
  catch(e){if(!ac.signal.aborted)setService(e.message);}finally{if(!ac.signal.aborted)setServiceBusy(false);}
 }
 function pick(a,b,name='Selected coordinates'){
  if(!valid(a,b)){setLoc('Choose coordinates within the supported India-region rectangle.');return;}
  req.current?.abort();setBusy(false);setData(null);setErr('');setLat(String(Number(a).toFixed(5)));setLon(String(Number(b).toFixed(5)));setLabel(name);setPoint([Number(a),Number(b)]);setLoc('Location selected. Select Calculate AQI to send approximate coordinates to AirSense and its model provider.');
 }
 async function search(e){e.preventDefault();georeq.current?.abort();const ac=new AbortController();georeq.current=ac;setSearchBusy(true);setPlaces([]);setSearchErr('');setSearched(false);
  try{const d=await api(`/search?q=${encodeURIComponent(query.trim())}`,ac.signal);if(!ac.signal.aborted){setPlaces(d.results);setSearched(true);}}
  catch(e){if(!ac.signal.aborted)setSearchErr(e.message);}finally{if(!ac.signal.aborted)setSearchBusy(false);}
 }
 async function calculate(e){e.preventDefault();if(!valid(lat,lon))return;req.current?.abort();const ac=new AbortController();req.current=ac;setBusy(true);setData(null);setErr('');setPoint([Number(lat),Number(lon)]);
  // Round before transmission: no precise GPS coordinates sent to server.
  const a=Number(lat).toFixed(1),b=Number(lon).toFixed(1);
  try{const d=await api(`/estimate?latitude=${a}&longitude=${b}`,ac.signal);if(!ac.signal.aborted)setData(d);}
  catch(e){if(!ac.signal.aborted)setErr(e.message);}finally{if(!ac.signal.aborted)setBusy(false);}
 }
 function locate(){if(!navigator.geolocation){setLoc('Geolocation is unavailable. Use map or coordinates.');return;}setLoc('Requesting location permission…');navigator.geolocation.getCurrentPosition(p=>{if(mounted.current)pick(p.coords.latitude,p.coords.longitude,'GPS selection');},()=>{if(mounted.current)setLoc('Location unavailable or permission denied. Use search or map.');},{enableHighAccuracy:false,timeout:10000,maximumAge:60000});}
 const current=data?.current;
 return <div className="nationwide-workspace">
  <section className="panel nationwide-panel nationwide-location"><h2>Choose a location</h2><p>CAMS model estimates · approximately 45 km resolution. Not official CPCB AQI or street-level readings.</p>
   <button type="button" className="secondary" disabled={serviceBusy} onClick={checkService}>{serviceBusy?'Checking…':'Check service availability'}</button>{service&&<p role="status">{service}</p>}
   <div className="nationwide-location-grid"><div className="nationwide-location-controls"><form className="nationwide-controls" onSubmit={search}><label>Search an Indian place<input value={query} onChange={e=>setQuery(e.target.value)} minLength={2} maxLength={80} required placeholder="Town, city or village"/></label><button type="submit" disabled={searchBusy}>{searchBusy?'Searching…':'Search'}</button></form>
   {searchErr&&<p role="alert">{searchErr}</p>}{searched&&!places.length&&<p>No indexed matches. Use map or coordinates.</p>}
   {places.length>0&&<div className="nationwide-places">{places.map((p,i)=><button type="button" className="secondary" key={`${p.latitude}-${p.longitude}-${i}`} onClick={()=>pick(p.latitude,p.longitude,`${p.name}, ${p.state}`)}>{p.name}{p.state?` — ${p.state}`:''}</button>)}</div>}
   <button type="button" className="secondary" onClick={locate}>Use my location (optional)</button><p role="status">{loc}</p>
   <form className="nationwide-controls" onSubmit={calculate}><label>Latitude<input type="number" step="any" min="6" max="38" value={lat} onChange={e=>{req.current?.abort();setBusy(false);setData(null);setErr('');setLat(e.target.value);setLabel('Custom coordinates');}} required/></label><label>Longitude<input type="number" step="any" min="67" max="98" value={lon} onChange={e=>{req.current?.abort();setBusy(false);setData(null);setErr('');setLon(e.target.value);setLabel('Custom coordinates');}} required/></label><button type="submit" disabled={busy||!valid(lat,lon)}>{busy?'Calculating…':'Calculate AQI'}</button></form>
   <p>Selected: {label}. Calculation transmits coordinates rounded to 0.1°; no location preference is stored by this workspace. Search terms are sent to the geocoding provider on submission.</p>{err&&<p role="alert">{err}</p>}
   </div><div className="nationwide-location-map">   <MapContainer center={[22,79]} zoom={4} scrollWheelZoom={false} className="nationwide-map"><TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/><ClickMap onPick={pick} point={point}/><CircleMarker center={point} radius={8} pathOptions={{color:'#16877e'}}><Popup>Selected point (not a station)</Popup></CircleMarker></MapContainer>
   <p>Click a point or type coordinates. The allowed rectangle includes nearby countries and seas; it is not a legal India boundary check. Map tiles are served by OpenStreetMap.</p>
   </div></div>
  </section>
  {data&&<><section className="panel nationwide-panel"><h2>Current model estimate</h2><div className="nationwide-score"><strong>{display(current)}</strong><span>{current.category||'Insufficient valid concentrations'}</span></div><p>Model valid time: {date(current.time)} · {data.cache_status} · retrieved {data.cache_age_seconds} seconds ago. This is retrieval age, not model issue age.</p><p>Returned model coordinates: {data.model_grid.latitude}, {data.model_grid.longitude}. Model run time is not available. Dominant pollutant candidate(s): {current.dominant.map(k=>LABELS[k]||k).join(', ')||'—'}.</p>{data.cache_status==='stale-cache'&&<p role="alert">Older cached provider data; current estimates may not reflect the latest model run.</p>}
  <div className="nationwide-table"><table><thead><tr><th>Pollutant</th><th>Current model value (µg/m³)</th><th>Rolling average (µg/m³)</th><th>Samples</th><th>Sub-index</th></tr></thead><tbody>{Object.entries(LABELS).map(([k,n])=>{const p=current.pollutants.find(x=>x.pollutant===k);return <tr key={k}><th scope="row">{n}</th><td>{fmt(data.current_concentrations[k])}</td><td>{p?fmt(p.concentration):'—'}</td><td>{p?`${p.samples}/${p.hours}`:'—'}</td><td>{p?p.lower===p.upper?p.lower:`${p.lower}–${p.upper}`:'—'}</td></tr>;})}</tbody></table></div>
  <p>NH₃ and Pb are not supplied by this model. CO is converted to mg/m³ internally. Ozone above the 8-hour breakpoint and open-ended severe bands are shown as ranges, not fabricated exact scores.</p></section>
  <section className="panel nationwide-panel"><h2>Model-based forecast</h2><p>CAMS forecasts transformed using the same rolling concentration windows, not trained AirSense predictions. Future values may change.</p><div className="nationwide-table"><table><thead><tr><th>Horizon</th><th>Valid time</th><th>Estimated AQI</th><th>Category</th></tr></thead><tbody>{data.forecasts.map(f=><tr key={f.horizon_hours}><th scope="row">+{f.horizon_hours}h</th><td>{date(f.time)}</td><td>{display(f)}</td><td>{f.category||'Unavailable'}</td></tr>)}</tbody></table></div></section></>}
  <OpenAQStations latitude={lat} longitude={lon}/>
  <section className="panel nationwide-panel"><h2>Data sources and methodology</h2><p>Air quality data: <a href="https://open-meteo.com/en/docs/air-quality-api" target="_blank" rel="noreferrer">Open-Meteo</a> and <a href="https://atmosphere.copernicus.eu/" target="_blank" rel="noreferrer">Copernicus CAMS</a>. Place names: Open-Meteo / GeoNames. Indian breakpoint reference: <a href="https://ies.gov.in/arthapedia/concept/national-air-quality-index" target="_blank" rel="noreferrer">Government of India</a>. For published official AQI, consult <a href="https://airquality.cpcb.gov.in/" target="_blank" rel="noreferrer">CPCB</a>. Free provider API is for non-commercial use, subject to limits.</p></section>
 </div>;
}
