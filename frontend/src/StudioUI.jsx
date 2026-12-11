import React,{useEffect,useRef,useState} from 'react';
import {Search, X, ArrowUpRight, MapPin, Layers, Clock3, ArrowRight} from 'lucide-react';
import {motion,useReducedMotion} from 'motion/react';
import {AQI_BANDS,aqiRange,aqiText,bandColor,filterPages,forecastPoints} from './studioDesign';

export function StudioReveal({children, className=''}) {
  const reduce=useReducedMotion();
  return <motion.div className={className} initial={reduce?false:{opacity:0,y:5}} animate={{opacity:1,y:0}} transition={{duration:reduce?0:0.2,ease:'easeOut'}}>{children}</motion.div>;
}

// Native dialog supplies modality, focus containment and Escape. No remote search.
export function WorkspaceCommand({groups,current,onNavigate}) {
  const dialog=useRef(null), trigger=useRef(null), search=useRef(null);
  const [query,setQuery]=useState('');
  const results=filterPages(groups,query);
  function open(){setQuery('');if(!dialog.current?.open){dialog.current.returnValue='';dialog.current.showModal();search.current?.focus();}}
  function close(){dialog.current?.close();}
  function choose(name){dialog.current?.close("navigate");onNavigate(name);}
  useEffect(()=>{
    function hotkey(e){if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!e.altKey&&!e.repeat){e.preventDefault();open();}}
    window.addEventListener('keydown',hotkey);return()=>window.removeEventListener('keydown',hotkey);
  },[]);
  return <><button ref={trigger} type="button" className="studio-command-trigger" onClick={open} aria-label="Search workspaces (Control or Command K)"><Search size={17} aria-hidden="true"/><span>Find a workspace</span><kbd>Ctrl K</kbd></button>
    <dialog ref={dialog} className="studio-command" aria-labelledby="studio-command-title" onClose={()=>{if(dialog.current?.returnValue!=="navigate")trigger.current?.focus();}}>
      <div className="studio-command-head"><h2 id="studio-command-title">Navigate AirSense</h2><button type="button" onClick={close} aria-label="Close workspace search"><X size={20}/></button></div>
      <form className="studio-command-input" onSubmit={e=>{e.preventDefault();if(results.length)choose(results[0].name);}}><Search size={18} aria-hidden="true"/><input ref={search} aria-label="Filter workspaces" placeholder="Search maps, forecasts, observations…" value={query} onChange={e=>setQuery(e.target.value)}/></form>
      <div className="studio-command-results"><p className="studio-caption" role="status">{results.length} workspace{results.length===1?'':'s'}</p>{results.map(({name,Icon,label,group})=><button type="button" key={name} className="studio-command-option" onClick={()=>choose(name)} aria-current={current===name?'page':undefined}><Icon size={18} aria-hidden="true"/><span><strong>{label}</strong><small>{group}</small></span><ArrowRight size={15} aria-hidden="true"/></button>)}{!results.length&&<p>No matching workspace. Try “map” or “forecast”.</p>}</div>
      <div className="studio-command-footer">Enter opens first match · Tab moves through results · Esc closes</div>
    </dialog></>;
}
export function ObservatoryIntro({navigate}) {
  return <StudioReveal className="studio-intro"><div className="studio-intro-copy"><div className="studio-kicker"><span/> India / environmental observatory</div><h2>Know the air.<br/>See the evidence.</h2><p>Explore modelled air quality, ground measurements and satellite observations in one place. Each source keeps its own units, timestamps and limitations.</p><div className="studio-intro-actions"><a href="#location-explorer" className="studio-light-action"><MapPin size={16}/> Explore a location <ArrowRight size={15}/></a><button type="button" onClick={()=>navigate('Satellite')}><Layers size={17}/> Satellite observations <ArrowUpRight size={15}/></button></div></div><div className="studio-field-art" aria-hidden="true"><svg viewBox="0 0 440 280" preserveAspectRatio="xMidYMid slice"><defs><pattern id="studio-grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="#8aaea6" strokeOpacity=".19"/></pattern></defs><rect width="440" height="280" fill="url(#studio-grid)"/>{Array.from({length:13},(_,i)=><path key={i} d={`M-40 ${30+i*19} C 90 ${-100+i*24}, 205 ${260+i*6}, 475 ${15+i*18}`} fill="none" stroke={i%3===0?'#b9d98e':'#7aa89b'} strokeOpacity={i%3===0?.65:.32} strokeWidth={i%3===0?1.7:1}/>) }<circle cx="280" cy="133" r="43" stroke="#d5e8bf" strokeDasharray="4 6" fill="none"/><circle cx="280" cy="133" r="5" fill="#d5e8bf"/><path d="M280 70V110M280 156V196M217 133H257M303 133H343" stroke="#d5e8bf" strokeOpacity=".8"/></svg><span>Atmospheric field · graphic, not data</span></div></StudioReveal>;
}
export function AQIReadout({current}) {
  const range=aqiRange(current), color=bandColor(current);
  return <div className="studio-readout grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]"><div><div className="studio-kicker">Indian-scale model estimate</div><div className="studio-score" style={{'--score-color':color}}>{aqiText(current)}</div><p className="studio-score-category">{current?.category||'Insufficient valid concentrations'}</p></div><div className="studio-scale-box"><div className="studio-scale-title"><span>AQI scale</span><span>0–500</span></div><div className="studio-scale-rail" aria-hidden="true">{AQI_BANDS.map(b=><div key={b.label} style={{flex:b.high-(b.low===0?0:b.low-1),background:b.color}}/>)}{range&&<span className="studio-scale-indicator" style={{left:`${range[0]/5}%`,width:`${(range[1]-range[0])/5}%`}}/>}</div><div className="studio-scale-labels" aria-hidden="true">{[0,100,200,300,400,500].map(v=><span key={v}>{v}</span>)}</div><p>{range&&range[0]!==range[1]?'A range is shown because an exact index cannot be resolved.':'Derived from CAMS concentrations, not a CPCB station reading.'}</p></div></div>;
}
export function ForecastExplorer({current,forecasts,formatDate}) {
  const points=forecastPoints(current,forecasts);
  const [hour,setHour]=useState(24);
  const selected=points.find(p=>p.horizon_hours===hour)||points[0];
  // X position uses actual elapsed time. No smoothing or invented intermediate readings.
  const x=h=>40+h/72*620, y=v=>204-v/500*176;
  return <div className="studio-forecast"><div className="studio-forecast-top"><div><div className="studio-kicker"><Clock3 size={14}/> Selected horizon</div><strong>{aqiText(selected)}</strong><span>{selected?.category||'Unavailable'} · {selected?.horizon_hours===0?'Current':`+${selected?.horizon_hours}h`}</span></div><p>{formatDate(selected?.time)}<br/>CAMS-derived estimate</p></div><svg className="studio-forecast-chart" viewBox="0 0 680 235" role="img" aria-label="AQI forecasts at the listed horizons; whiskers indicate ranges. Exact numbers are available in the table.">{AQI_BANDS.map(b=><rect key={b.label} x="40" y={y(b.high)} width="620" height={y(Math.max(0,b.low-1))-y(b.high)} fill={b.color} opacity=".07"/>)}{[0,100,200,300,400,500].map(v=><g key={v}><line x1="40" y1={y(v)} x2="660" y2={y(v)} stroke="currentColor" opacity=".13"/><text x="30" y={y(v)+4} textAnchor="end" fill="currentColor" fontSize="11">{v}</text></g>)}<line x1={x(selected?.horizon_hours||0)} x2={x(selected?.horizon_hours||0)} y1="28" y2="204" stroke="currentColor" strokeDasharray="3 4" opacity=".5"/>{points.map(p=>p.plotRange&&<g key={p.horizon_hours}><line x1={x(p.horizon_hours)} x2={x(p.horizon_hours)} y1={y(p.plotRange[0])} y2={y(p.plotRange[1])} stroke={bandColor(p)} strokeWidth="4"/><circle cx={x(p.horizon_hours)} cy={y(p.plotRange[0])} r={hour===p.horizon_hours?5:3.5} fill={bandColor(p)} stroke="var(--surface)" strokeWidth="1.5"/>{p.plotRange[1]!==p.plotRange[0]&&<circle cx={x(p.horizon_hours)} cy={y(p.plotRange[1])} r="3.5" fill={bandColor(p)}/>}</g>)}{[0,12,24,48,72].map(h=><text key={h} x={x(h)} y="224" fill="currentColor" textAnchor="middle" fontSize="11">{h===0?'Now':`+${h}h`}</text>)}</svg><div className="studio-horizons" role="group" aria-label="Choose forecast horizon">{points.map(p=><button type="button" key={p.horizon_hours} aria-pressed={hour===p.horizon_hours} onClick={()=>setHour(p.horizon_hours)}><span>{p.horizon_hours===0?'Now':`+${p.horizon_hours}h`}</span><strong>{aqiText(p)}</strong></button>)}</div><p className="studio-caption">Discrete forecast horizons. Vertical marks show unresolved AQI ranges; missing data is not plotted.</p></div>;
}
