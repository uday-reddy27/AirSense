// Pure presentation helpers. Missing readings stay missing; no fabricated values.
export const AQI_BANDS = Object.freeze([
  {label:'Good',low:0,high:50,color:'#35a56e'},
  {label:'Satisfactory',low:51,high:100,color:'#86ae48'},
  {label:'Moderate',low:101,high:200,color:'#d2a22c'},
  {label:'Poor',low:201,high:300,color:'#d67b3b'},
  {label:'Very poor',low:301,high:400,color:'#c7504c'},
  {label:'Severe',low:401,high:500,color:'#944567'}
]);
const score = v => typeof v === 'number' && Number.isFinite(v) && v >= 0 && v <= 500;
export function aqiRange(value) {
  if (!value) return null;
  if (score(value.aqi)) return [value.aqi,value.aqi];
  const r=value.range;
  return Array.isArray(r)&&r.length===2&&score(r[0])&&score(r[1])&&r[0]<=r[1]?[r[0],r[1]]:null;
}
export function aqiText(value) {
  const r=aqiRange(value);
  return !r?'Unavailable':r[0]===r[1]?String(r[0]):`${r[0]}–${r[1]}`;
}
export function bandColor(value) {
  const r=aqiRange(value);
  if(!r) return 'var(--muted)';
  const band=AQI_BANDS.find(b=>r[0]>=b.low&&r[1]<=b.high);
  return band?.color || 'var(--muted)';
}
export function filterPages(groups, query) {
  const words=String(query||'').trim().toLowerCase().split(/\s+/).filter(Boolean);
  return groups.flatMap(({group,pages})=>pages.map(([name,Icon,label])=>({group,name,Icon,label:label||name})))
    .filter(p=>words.every(w=>`${p.group} ${p.name} ${p.label}`.toLowerCase().includes(w)));
}
export function forecastPoints(current, forecasts) {
  return [{...current,horizon_hours:0}, ...(Array.isArray(forecasts)?forecasts:[])]
    .filter(p=>Number.isInteger(p.horizon_hours)&&p.horizon_hours>=0&&p.horizon_hours<=72)
    .map(p=>({...p,plotRange:aqiRange(p)}));
}
