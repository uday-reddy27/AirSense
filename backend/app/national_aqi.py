"""Indian breakpoint-based model estimate, not CPCB's regulatory AQI calculator."""
from datetime import datetime, timedelta, timezone
from math import isfinite, floor

# Published category upper breakpoints; CO in mg/m3, others in ug/m3.
BREAKS = {'pm2_5':(30,60,90,120,250), 'pm10':(50,100,250,350,430),
          'nitrogen_dioxide':(40,80,180,280,400), 'sulphur_dioxide':(40,80,380,800,1600),
          'carbon_monoxide':(1,2,10,17,34), 'ozone':(50,100,168,208),
          'ammonia':(200,400,800,1200,1800), 'lead':(.5,1,2,3,3.5)}
KEYS = tuple(BREAKS)[:6]
BANDS = (0,50,100,200,300,400)
CATEGORIES = ('Good','Satisfactory','Moderate','Poor','Very Poor','Severe')

def number(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and isfinite(x) and x>=0

def category(x):
    return CATEGORIES[sum(x > b for b in BANDS[1:])]

def index(key, concentration):
    """Continuous breakpoint interpolation; return a range for unresolved upper bands."""
    if key not in BREAKS or not number(concentration):
        raise ValueError('Invalid concentration')
    lo = 0
    for i, hi in enumerate(BREAKS[key]):
        if concentration <= hi:
            v = BANDS[i]+(BANDS[i+1]-BANDS[i])*(concentration-lo)/(hi-lo)
            n = min(BANDS[i+1], max(BANDS[i]+(1 if i else 0), floor(v+.5)))
            return n,n
        lo = hi
    # No invented upper breakpoint; O3 higher bands use one-hour monitoring.
    return (301,500) if key=='ozone' else (401,500)

def parse_hourly(payload):
    """Validate aligned model values, convert to UTC, never infer absent units."""
    offset = payload.get('utc_offset_seconds')
    if not isinstance(offset,int) or abs(offset)>50400:
        raise ValueError('Invalid timezone offset')
    tz = timezone(timedelta(seconds=offset))
    hourly, units = payload['hourly'], payload['hourly_units']
    times = hourly['time']
    if not isinstance(times,list) or not 24 <= len(times) <= 240:
        raise ValueError('Invalid time axis')
    local = [datetime.fromisoformat(t) for t in times]
    if any(t.tzinfo is not None or t.minute or t.second or t.microsecond for t in local):
        raise ValueError('Invalid local time axis')
    stamps = [t.replace(tzinfo=tz).astimezone(timezone.utc) for t in local]
    if any(t.minute or t.second or t.microsecond for t in stamps) and offset % 3600 == 0:
        raise ValueError('Invalid time axis alignment')
    if any(b-a != timedelta(hours=1) for a,b in zip(stamps,stamps[1:])):
        raise ValueError('Nonconsecutive timestamps')
    rows = {t:{} for t in stamps}
    for key in KEYS:
        vals = hourly.get(key)
        unit = str(units.get(key,'')).replace('μ','µ')
        if not isinstance(vals,list) or len(vals)!=len(stamps) or unit!='µg/m³':
            continue
        for t,v in zip(stamps,vals):
            if number(v): rows[t][key] = v
    if not any(rows.values()): raise ValueError('No valid concentrations')
    return rows

def estimate(rows, at):
    parts = []
    for key in KEYS:
        hours = 8 if key in ('carbon_monoxide','ozone') else 24
        samples = [rows.get(at-timedelta(hours=i),{}).get(key) for i in range(hours)]
        valid = [v for v in samples if number(v)]
        if len(valid) < (8 if hours==8 else 16) or samples[0] is None: continue
        avg = sum(valid)/len(valid)
        lower,upper = index(key,avg/1000 if key=='carbon_monoxide' else avg)
        parts.append(dict(pollutant=key, concentration=round(avg,4), unit='µg/m³', hours=hours,
                          samples=len(valid), lower=lower, upper=upper))
    result = dict(time=at.isoformat(), pollutants=parts, aqi=None, range=None, category=None, dominant=[])
    if len(parts)<3 or not any(p['pollutant'] in ('pm2_5','pm10') for p in parts): return result
    lo=max(p['lower'] for p in parts); hi=max(p['upper'] for p in parts)
    result.update(aqi=lo if lo==hi else None, range=[lo,hi], category=category(lo) if category(lo)==category(hi) else category(lo)+' to '+category(hi),
                  dominant=[p['pollutant'] for p in parts if p['upper']>=lo])
    return result
