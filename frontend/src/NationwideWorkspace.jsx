import React, {useEffect,useRef,useState} from 'react';
import {MapContainer,TileLayer,Popup,useMapEvents,useMap,CircleMarker,Marker,Tooltip} from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import './nationwide.css';
import OpenAQStations from './OpenAQStations';
import L from 'leaflet';
import {AtlasScore,AtlasPollutants,AtlasForecast,AtlasContext,AtlasWatchlist,POLLUTANTS as LABELS} from './AtlasUI';
import {ATLAS_CITIES,validCoordinates as valid,gridKey,rememberPreset,formatNumber as fmt,formatTime as date,scorePresentation,markerStyle,createIntentGuard} from './atlasDesign';
import {MapPin,Search,LocateFixed} from 'lucide-react';
async function api(path,signal){
 const r=await fetch(`${import.meta.env.VITE_API_BASE||''}/api/nationwide${path}`,{signal,cache:'no-store',credentials:'same-origin'});
 if(!r.ok){const body=await r.json().catch(()=>null);throw new Error(typeof body?.detail==='string'?body.detail:`HTTP ${r.status}`);}
 return r.json();
}
function ClickMap({onPick,point}){
 const map=useMap();
 useMapEvents({click:e=>onPick(e.latlng.lat,e.latlng.lng)});
 useEffect(()=>{if(point)map.panTo(point,{animate:!window.matchMedia('(prefers-reduced-motion: reduce)').matches});},[map,point?.[0],point?.[1]]);
 return null;
}
export default function NationwideWorkspace(){
 const [query,setQuery]=useState(''); const [places,setPlaces]=useState([]); const [searched,setSearched]=useState(false);
 const [lat,setLat]=useState('17.385'); const [lon,setLon]=useState('78.4867'); const [label,setLabel]=useState('Hyderabad');
 const [point,setPoint]=useState([17.385,78.4867]); const [snapshots,setSnapshots]=useState({}); const [data,setData]=useState(null); const [err,setErr]=useState(''); const [searchErr,setSearchErr]=useState(''); const [loc,setLoc]=useState('');
 const [service,setService]=useState(null); const [serviceBusy,setServiceBusy]=useState(false);
 const [busy,setBusy]=useState(false); const [searchBusy,setSearchBusy]=useState(false);
 const req=useRef(null), georeq=useRef(null), serviceReq=useRef(null), mounted=useRef(true);
 const gps=useRef(createIntentGuard());
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;gps.current.invalidate();req.current?.abort();georeq.current?.abort();serviceReq.current?.abort();};},[]);
 async function checkService(){serviceReq.current?.abort();const ac=new AbortController();serviceReq.current=ac;setServiceBusy(true);
  try{const d=await api('/status',ac.signal);if(!ac.signal.aborted)setService(d.configured?`Service storage ready · ${d.storage==='shared-postgresql'?'shared cloud cache':'local cache'}. Provider availability is checked when you calculate.`:'Service storage unavailable. Try again later.');}
  catch(e){if(!ac.signal.aborted)setService(e.message);}finally{if(!ac.signal.aborted)setServiceBusy(false);}
 }
 function pick(a,b,name='Selected coordinates'){
  gps.current.invalidate();
  if(!valid(a,b)){setLoc('Choose coordinates within the supported India-region rectangle.');return;}
  req.current?.abort();setBusy(false);setData(null);setErr('');setLat(String(Number(a).toFixed(5)));setLon(String(Number(b).toFixed(5)));setLabel(name);setPoint([Number(a),Number(b)]);setLoc('Location selected. Select Calculate AQI to send approximate coordinates to AirSense and its model provider.');
 }
 async function search(e){e.preventDefault();gps.current.invalidate();setLoc('');georeq.current?.abort();const ac=new AbortController();georeq.current=ac;setSearchBusy(true);setPlaces([]);setSearchErr('');setSearched(false);
  try{const d=await api(`/search?q=${encodeURIComponent(query.trim())}`,ac.signal);if(!ac.signal.aborted){setPlaces(d.results);setSearched(true);}}
  catch(e){if(!ac.signal.aborted)setSearchErr(e.message);}finally{if(!ac.signal.aborted)setSearchBusy(false);}
 }
 async function calculate(e){e.preventDefault();if(!valid(lat,lon))return;gps.current.invalidate();setLoc('');req.current?.abort();const ac=new AbortController();req.current=ac;setBusy(true);setData(null);setErr('');setPoint([Number(lat),Number(lon)]);
  // Round before transmission: no precise GPS coordinates sent to server.
  const a=Number(lat).toFixed(1),b=Number(lon).toFixed(1);
  try{const d=await api(`/estimate?latitude=${a}&longitude=${b}`,ac.signal);if(!ac.signal.aborted){setData(d);setSnapshots(old=>rememberPreset(old,gridKey(a,b),d));}}
  catch(e){if(!ac.signal.aborted)setErr(e.message);}finally{if(!ac.signal.aborted)setBusy(false);}
 }
 function editQuery(value){gps.current.invalidate();setLoc('');georeq.current?.abort();setSearchBusy(false);setPlaces([]);setSearchErr('');setSearched(false);setQuery(value);}
 function editCoordinate(setter,value){gps.current.invalidate();req.current?.abort();setBusy(false);setData(null);setErr('');setLoc('');setter(value);setLabel('Custom coordinates');}
 function locate(){
  const ticket=gps.current.begin();
  if(!navigator.geolocation){setLoc('Geolocation is unavailable. Use map or coordinates.');return;}
  setLoc('Requesting location permission…');
  const current=()=>mounted.current&&gps.current.isCurrent(ticket);
  navigator.geolocation.getCurrentPosition(p=>{if(current())pick(p.coords.latitude,p.coords.longitude,'GPS selection');},()=>{if(current())setLoc('Location unavailable or permission denied. Use search or map.');},{enableHighAccuracy:false,timeout:10000,maximumAge:60000});
 }

 const current=data?.current;
 return <div className="nationwide-workspace atlas-workspace">
  <div className="atlas-grid">
   <section id="location-explorer" className="panel nationwide-panel atlas-map-panel"><div className="atlas-card-head"><h2>Air quality map</h2><MapPin size={17}/></div>
   <div className="atlas-map-wrap" role="region" aria-label="Interactive map; alternative coordinate and location controls follow"><MapContainer center={[17.385,78.4867]} zoom={6} scrollWheelZoom={false} className="nationwide-map atlas-map"><TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/><ClickMap onPick={pick} point={point}/>{ATLAS_CITIES.map(c=><CircleMarker key={c.name} center={[c.latitude,c.longitude]} radius={5} pathOptions={{color:'#8da6b1',fillColor:'#657783',fillOpacity:.85,bubblingMouseEvents:false}} eventHandlers={{click:()=>pick(c.latitude,c.longitude,c.name)}}><Tooltip>{c.name} · preset location</Tooltip></CircleMarker>)}<CircleMarker center={point} radius={10} pathOptions={{color:'#c1e5d2',fillColor:'#137e73',fillOpacity:.65}}><Popup>Selected point (not a station)</Popup></CircleMarker>{Object.entries({...snapshots,...(data?{[gridKey(lat,lon)]:data}:{})}).map(([key,d])=>{const g=d.model_grid,s=scorePresentation(d.current),colors=markerStyle(d.current);return s.range&&g&&Number.isFinite(g.latitude)&&Number.isFinite(g.longitude)?<Marker key={key} position={[g.latitude,g.longitude]} icon={L.divIcon({className:'atlas-map-pin',html:`<span style="background:${colors.background};color:${colors.foreground}">${s.text}</span>`,iconSize:[56,30],iconAnchor:[28,15]})} title={`Model grid estimate ${s.text}; not a ground station`} alt={`Model grid estimate ${s.text}; not a ground station`}><Popup>Model grid estimate: {s.text}<br/>{date(d.current?.time)}<br/>{d.cache_status} · not a ground station</Popup></Marker>:null;})}</MapContainer></div>
   <form className="atlas-search" onSubmit={search}><label>Search an Indian place<input value={query} onChange={e=>editQuery(e.target.value)} minLength={2} maxLength={80} required placeholder="Town, city or village"/></label><button type="submit" className="secondary" disabled={searchBusy}><Search size={15}/>{searchBusy?'Searching…':'Search'}</button><button type="button" className="secondary" onClick={locate}><LocateFixed size={16}/> Use my location (optional)</button></form>
   {searchErr&&<p role="alert">{searchErr}</p>}{searched&&!places.length&&<p role="status">No indexed matches. Use map or coordinates.</p>}
   {places.length>0&&<div className="nationwide-places" role="group" aria-label="Search results">{places.map((p,i)=><button type="button" className="secondary" key={`${p.latitude}-${p.longitude}-${i}`} onClick={()=>pick(p.latitude,p.longitude,p.state?`${p.name}, ${p.state}`:p.name)}>{p.name}{p.state?` — ${p.state}`:''}</button>)}</div>}
   <form className="atlas-coordinates" onSubmit={calculate}><label>Latitude<input type="number" step="any" min="6" max="38" value={lat} onChange={e=>editCoordinate(setLat,e.target.value)} required/></label><label>Longitude<input type="number" step="any" min="67" max="98" value={lon} onChange={e=>editCoordinate(setLon,e.target.value)} required/></label><button type="submit" className="primary" disabled={busy||!valid(lat,lon)}>{busy?'Calculating…':'Calculate AQI'}</button></form>
   {loc&&<p role="status">{loc}</p>}{err&&<p role="alert" className="atlas-error">{err}</p>}
   <p className="atlas-muted">Select a point or preset. AQI requests round coordinates to 0.1°. Numbers mark returned model grids, not stations. The permitted rectangle includes neighbouring countries and seas. OpenStreetMap tiles and submitted search terms use external providers.</p>
   </section>
   <AtlasScore data={data} label={label} busy={busy}/>
   <AtlasPollutants data={data}/><AtlasForecast data={data}/><AtlasContext/><AtlasWatchlist snapshots={snapshots} point={[lat,lon]} onPick={pick}/>
  </div>
  {data&&<details className="panel nationwide-panel atlas-details"><summary>Concentration details and forecast evidence</summary><p>Model valid time: {date(current?.time)} · {data.cache_status} · age at retrieval {data.cache_age_seconds} seconds. Returned model coordinates: {data.model_grid.latitude}, {data.model_grid.longitude}. Model run time unavailable. Dominant pollutant candidate(s): {current.dominant.map(k=>LABELS[k]||k).join(', ')||'—'}.</p>
  <div className="nationwide-table"><table><thead><tr><th>Pollutant</th><th>Current model value (µg/m³)</th><th>Rolling average (µg/m³)</th><th>Samples</th><th>Sub-index</th></tr></thead><tbody>{Object.entries(LABELS).map(([k,n])=>{const p=current.pollutants.find(x=>x.pollutant===k);return <tr key={k}><th scope="row">{n}</th><td>{fmt(data.current_concentrations[k])}</td><td>{p?fmt(p.concentration):'—'}</td><td>{p?`${p.samples}/${p.hours}`:'—'}</td><td>{p?p.lower===p.upper?p.lower:`${p.lower}–${p.upper}`:'—'}</td></tr>;})}</tbody></table></div>
  <p>NH₃ and Pb are not supplied by this model. CO is converted to mg/m³ internally. Ozone above the 8-hour breakpoint and open-ended severe bands are shown as ranges.</p><div className="nationwide-table"><table><thead><tr><th>Horizon</th><th>Valid time</th><th>Estimated AQI</th><th>Category</th></tr></thead><tbody>{data.forecasts.map(f=><tr key={f.horizon_hours}><th scope="row">+{f.horizon_hours}h</th><td>{date(f.time)}</td><td>{scorePresentation(f).text}</td><td>{f.category||'Unavailable'}</td></tr>)}</tbody></table></div></details>}
  <OpenAQStations latitude={lat} longitude={lon}/>
  <section className="panel nationwide-panel"><h2>Data sources and methodology</h2><button type="button" className="secondary" disabled={serviceBusy} onClick={checkService}>{serviceBusy?'Checking…':'Check service availability'}</button>{service&&<p role="status">{service}</p>}<p>Air quality data: <a href="https://open-meteo.com/en/docs/air-quality-api" target="_blank" rel="noreferrer">Open-Meteo</a> and <a href="https://atmosphere.copernicus.eu/" target="_blank" rel="noreferrer">Copernicus CAMS</a>. Place names: Open-Meteo / GeoNames. Indian breakpoint reference: <a href="https://ies.gov.in/arthapedia/concept/national-air-quality-index" target="_blank" rel="noreferrer">Government of India</a>. For published official AQI, consult <a href="https://airquality.cpcb.gov.in/" target="_blank" rel="noreferrer">CPCB</a>. Free provider API is for non-commercial use, subject to limits.</p></section>
 </div>;
}
