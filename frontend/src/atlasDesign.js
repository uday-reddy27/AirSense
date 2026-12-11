import {aqiRange,aqiText,bandColor} from './studioDesign.js';

// Presets are navigation targets, not monitoring stations or live measurements.
export const ATLAS_CITIES=Object.freeze([
 {name:'Hyderabad',latitude:17.385,longitude:78.4867},
 {name:'Delhi',latitude:28.6139,longitude:77.209},
 {name:'Mumbai',latitude:19.076,longitude:72.8777},
 {name:'Bengaluru',latitude:12.9716,longitude:77.5946},
 {name:'Chennai',latitude:13.0827,longitude:80.2707},
 {name:'Kolkata',latitude:22.5726,longitude:88.3639},
 {name:'Warangal',latitude:17.9689,longitude:79.5941}
].map(Object.freeze));
export const ATLAS_HORIZONS=Object.freeze([0,1,3,6,12,24,48,72]);
export function validCoordinates(lat,lon){
 return String(lat??'').trim()!==''&&String(lon??'').trim()!==''&&Number.isFinite(Number(lat))&&Number.isFinite(Number(lon))&&Number(lat)>=6&&Number(lat)<=38&&Number(lon)>=67&&Number(lon)<=98;
}
export function gridKey(lat,lon){
 return validCoordinates(lat,lon)?`${Number(lat).toFixed(1)},${Number(lon).toFixed(1)}`:null;
}
export function snapshotForCity(snapshots,city){return snapshots[gridKey(city.latitude,city.longitude)]||null;}
// Bound ephemeral storage to presets; arbitrary/GPS points are never stored in the watchlist.
export function rememberPreset(snapshots,key,response){
 if(!ATLAS_CITIES.some(c=>gridKey(c.latitude,c.longitude)===key))return snapshots;
 return {...snapshots,[key]:response};
}
export function atlasForecast(current,forecasts){
 const rows=Array.isArray(forecasts)?forecasts:[];
 return ATLAS_HORIZONS.map(h=>({...(h===0?current:rows.find(p=>p?.horizon_hours===h)),horizon_hours:h}));
}
export function scorePresentation(point){return {text:aqiText(point),range:aqiRange(point),color:bandColor(point),category:point?.category||'Unavailable'};}
export function formatNumber(value){return typeof value==='number'&&Number.isFinite(value)?value.toLocaleString('en-IN',{maximumFractionDigits:2}):'—';}
export function formatTime(value){if(!value)return '—';const d=new Date(value);return Number.isFinite(d.getTime())?new Intl.DateTimeFormat('en-IN',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Kolkata'}).format(d)+' IST':'—';}
// Compute an AA-appropriate black/white label for solid category-colored markers.
export function markerStyle(point){
 const s=scorePresentation(point), background=/^#[0-9a-f]{6}$/i.test(s.color)?s.color:'#aebbc2';
 const linear=hex=>{const v=parseInt(hex,16)/255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;};
 const luminance=.2126*linear(background.slice(1,3))+.7152*linear(background.slice(3,5))+.0722*linear(background.slice(5,7));
 return {background,foreground:luminance>.179?'#000000':'#ffffff'};
}

// A browser location request cannot be aborted. Invalidate its ticket on newer intent.
export function createIntentGuard(){
 let version=0;
 return {begin:()=>++version,invalidate:()=>{version++;},isCurrent:ticket=>ticket===version};
}
// Arrow navigation follows chronological order, independent of CSS grid columns.
export function nextForecastHour(hour,key){
 const i=ATLAS_HORIZONS.indexOf(hour);
 if(i<0)return null;
 if(key==='Home')return ATLAS_HORIZONS[0];
 if(key==='End')return ATLAS_HORIZONS[ATLAS_HORIZONS.length-1];
 if(key==='ArrowRight'||key==='ArrowDown')return ATLAS_HORIZONS[Math.min(i+1,ATLAS_HORIZONS.length-1)];
 if(key==='ArrowLeft'||key==='ArrowUp')return ATLAS_HORIZONS[Math.max(i-1,0)];
 return null;
}
