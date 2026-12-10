"""Optional OpenAQ v3 station service. No polling, database writes or client secrets."""
import os
import json
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from math import asin, cos, radians, sin, sqrt, isfinite
from threading import Lock, BoundedSemaphore
from time import monotonic, time

import httpx
from fastapi import APIRouter, HTTPException, Query
from . import environment_cloud as shared
from .national_aqi import BREAKS, index, category, number

router = APIRouter(prefix='/api/openaq', tags=['OpenAQ station observations'])
BASE = 'https://api.openaq.org/v3'
SOURCE = 'OpenAQ v3'
ALIASES = dict(pm25='pm2_5', pm10='pm10', no2='nitrogen_dioxide', so2='sulphur_dioxide', co='carbon_monoxide', o3='ozone', nh3='ammonia', pb='lead')
LOCK = Lock()
STRIPES = [Lock() for _ in range(32)]
ACTIVE = BoundedSemaphore(2)
CACHE = OrderedDict()
EVENTS = deque()
DAY, COUNT, BLOCK = -1, 0, 0
MAX_BYTES = 2_000_000


def key():
    return os.getenv('OPENAQ_API_KEY', '').strip()


def configured():
    if not key():
        raise HTTPException(503, 'OpenAQ is not configured on this server')


def obj(v):
    return v if isinstance(v, dict) else {}


def txt(v, cap=200):
    return v[:cap] if isinstance(v, str) else ''


def positive_id(v):
    return type(v) is int and 0 < v <= 2147483647


def stamp(v):
    try:
        s = obj(v).get('utc')
        if not isinstance(s, str): return None
        t = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return t.astimezone(timezone.utc) if t.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def coords(v):
    a, b = obj(v).get('latitude'), obj(v).get('longitude')
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and isfinite(x) for x in (a,b)): return None
    return (a,b) if -90 <= a <= 90 and -180 <= b <= 180 else None


def distance(a,b,c,d):
    h=sin(radians(c-a)/2)**2 + cos(radians(a))*cos(radians(c))*sin(radians(d-b)/2)**2
    return 6371.0088*2*asin(sqrt(max(0,min(1,h))))


def mass(v, unit):
    if not number(v): return None
    u = unit.lower().replace('μ','u').replace('µ','u').replace('³','3').replace(' ','')
    if u in ('ug/m3', 'ug/m^3'): return float(v)
    if u in ('mg/m3', 'mg/m^3') and isfinite(v*1000): return float(v)*1000
    return None  # ppm/ppb need a declared conversion basis; never guess.


def request(path, params):
    configured()
    try:
        with httpx.Client(timeout=shared.provider_timeout(15,5),follow_redirects=False) as client:
            with client.stream('GET', BASE+path, params=params, headers={'X-API-Key':key(),'Accept':'application/json'}) as r:
                r.raise_for_status()
                body=bytearray()
                for chunk in r.iter_bytes():
                    shared.check_deadline()
                    body.extend(chunk)
                    if len(body)>MAX_BYTES: raise ValueError('Oversized response')
        data=json.loads(body)
        if not isinstance(data,dict) or not isinstance(data.get('results'),list) or len(data['results'])>100:
            raise ValueError('Invalid response')
        return data
    except httpx.HTTPStatusError as e:
        code=e.response.status_code
        if code==429:
            global BLOCK
            with LOCK: BLOCK=max(BLOCK,monotonic()+300)
            raise HTTPException(503,'OpenAQ quota reached; retry later',headers={'Retry-After':'300'}) from None
        if code in (401,403): raise HTTPException(503,'OpenAQ credentials or access rejected') from None
        if code==404: raise HTTPException(404,'OpenAQ resource not found') from None
        raise HTTPException(502,'OpenAQ returned an unsuccessful response') from None
    except (httpx.RequestError, ValueError, TypeError, OverflowError):
        raise HTTPException(503,'OpenAQ unavailable or invalid response',headers={'Retry-After':'60'}) from None


def cached(path, params, ttl):
    """Every outbound request counts, including failed calls. No stale data on auth failures."""
    global DAY, COUNT
    configured()
    if shared.enabled():
        return shared.run('openaq',[path,params],lambda:request(path,params),ttl)
    k=(path,tuple(sorted(params.items())))
    with STRIPES[hash(k)%len(STRIPES)]:
        with LOCK:
            now=monotonic(); old=CACHE.get(k)
            if old and now-old[0]<ttl:
                CACHE.move_to_end(k)
                return old[1], 'cached', int(now-old[0])
            day=int(time()//86400)
            if day!=DAY: DAY,COUNT=day,0
            while EVENTS and EVENTS[0]<=now-60: EVENTS.popleft()
            if COUNT>=200 or len(EVENTS)>=12 or now<BLOCK or not ACTIVE.acquire(blocking=False):
                raise HTTPException(503,'OpenAQ request budget reached',headers={'Retry-After':'60'})
            COUNT+=1; EVENTS.append(now)
        try:
            data=request(path,params)
            with LOCK:
                CACHE[k]=(monotonic(),data); CACHE.move_to_end(k)
                while len(CACHE)>192: CACHE.popitem(last=False)
            return data,'provider',0
        finally: ACTIVE.release()


def station(row):
    row=obj(row); i=row.get('id'); point=coords(row.get('coordinates'))
    if not positive_id(i) or obj(row.get('country')).get('code')!='IN' or row.get('isMobile') is not False or point is None:
        return None
    sensors=[]; ids=set()
    for s in (row.get('sensors') if isinstance(row.get('sensors'),list) else [])[:100]:
        s=obj(s); p=obj(s.get('parameter')); sid=s.get('id')
        if not positive_id(sid) or sid in ids: continue
        ids.add(sid)
        name=txt(p.get('name'),60).lower(); unit=txt(p.get('units'),40)
        sensors.append(dict(id=sid,parameter=name,pollutant=ALIASES.get(name),unit=unit,display_name=txt(p.get('displayName')) or name))
    licenses=[]
    for lic in (row.get('licenses') if isinstance(row.get('licenses'),list) else [])[:30]:
        lic=obj(lic); a=obj(lic.get('attribution'))
        licenses.append(dict(id=lic.get('id') if positive_id(lic.get('id')) else None,name=txt(lic.get('name')), attribution=txt(a.get('name')),attribution_url=txt(a.get('url'),500),date_from=txt(lic.get('dateFrom'),40),date_to=txt(lic.get('dateTo'),40)))
    last=stamp(row.get('datetimeLast'))
    return dict(id=i,name=txt(row.get('name')) or f'Station {i}',locality=txt(row.get('locality')),latitude=point[0],longitude=point[1],provider=txt(obj(row.get('provider')).get('name')),owner=txt(obj(row.get('owner')).get('name')),reference_monitor=row.get('isMonitor') is True,sensors=sensors,licenses=licenses,last_reported=last.isoformat() if last else None,source_url=f'https://explore.openaq.org/locations/{i}')


def station_detail(i):
    payload,_,_=cached(f'/locations/{i}',{},3600)
    matches=[s for r in payload['results'] if (s:=station(r)) and s['id']==i]
    if len(matches)!=1: raise HTTPException(404,'Indian stationary location unavailable')
    return matches[0]


def freshness(t,now):
    if t is None: return 'unknown'
    age=(now-t).total_seconds()
    if age<0: return 'future'
    return 'recent' if age<=10800 else 'stale'


def latest_rows(payload,s,now):
    sensors={p['id']:p for p in s['sensors']}; output={}; conflicts=set()
    for row in payload['results']:
        r=obj(row); sid=r.get('sensorsId'); t=stamp(r.get('datetime'))
        if not positive_id(sid) or sid not in sensors or r.get('locationsId')!=s['id'] or t is None or t>now: continue
        p=sensors[sid]; val=r.get('value')
        candidate=dict(**p,time=t.isoformat(),value=val if number(val) else None,concentration_ug_m3=mass(val,p['unit']))
        old=output.get(sid)
        if old and old['time']==candidate['time'] and old!=candidate: conflicts.add(sid)
        if old is None or candidate['time']>old['time']: output[sid]=candidate
    return [dict(**r,freshness=freshness(stamp({'utc':r['time']}),now)) for sid,r in sorted(output.items()) if sid not in conflicts]


@router.get('/status')
def status():
    return dict(configured=bool(key()) and (not shared.enabled() or shared.storage_ready('openaq')),source=SOURCE,coverage='Indian stationary locations; availability varies',note='No live provider request performed')


@router.get('/nearby')
@shared.cloud_deadline
def nearby(latitude:float=Query(...,ge=6,le=38),longitude:float=Query(...,ge=67,le=98)):
    if not isfinite(latitude) or not isfinite(longitude): raise HTTPException(422,'Invalid coordinates')
    a,b=round(latitude,2),round(longitude,2)
    data,state,age=cached('/locations',dict(coordinates=f'{a:.2f},{b:.2f}',radius=25000,iso='IN',mobile='false',limit=100,page=1),900)
    by_id={}
    for row in data['results']:
        s=station(row)
        if not s: continue
        km=distance(a,b,s['latitude'],s['longitude'])
        if km<=25: by_id[s['id']]=dict(**s,distance_km=round(km,2),freshness=freshness(stamp({'utc':s['last_reported']}),datetime.now(timezone.utc)))
    found=obj(data.get('meta')).get('found')
    partial=len(data['results'])>=100 or not (type(found) is int and found<=len(data['results']))
    return dict(source=SOURCE,query={'latitude':a,'longitude':b},radius_km=25,results=sorted(by_id.values(),key=lambda s:(s['distance_km'],s['id'])),partial=partial,cache_status=state,cache_age_seconds=age,note='Distance from rounded search coordinates; not proof of local exposure or exhaustive coverage.')


@router.get('/station')
@shared.cloud_deadline
def readings(location_id:int=Query(...,gt=0,le=2147483647)):
    s=station_detail(location_id)
    payload,state,age=cached(f'/locations/{location_id}/latest',dict(limit=100,page=1),300)
    return dict(source=SOURCE,station=s,readings=latest_rows(payload,s,datetime.now(timezone.utc)),partial=len(payload['results'])>=100,cache_status=state,cache_age_seconds=age,note='Latest sensor values may have different averaging periods; not composite AQI.')


def hourly_rows(payload,sensor,begin,end):
    output={}; conflicts=set()
    for raw in payload['results']:
        r=obj(raw); p=obj(r.get('parameter')); period=obj(r.get('period')); cov=obj(r.get('coverage'))
        a,b=stamp(period.get('datetimeFrom')),stamp(period.get('datetimeTo'))
        if a is None or b is None or a<begin or b>end or b-a!=timedelta(hours=1): continue
        if txt(p.get('name')).lower()!=sensor['parameter'] or txt(p.get('units'),40)!=sensor['unit']: continue
        val=r.get('value'); ug=mass(val,sensor['unit']); coverage=cov.get('percentCoverage'); complete=cov.get('percentComplete')
        eligible=(ug is not None and obj(r.get('flagInfo')).get('hasFlags') is False and number(coverage) and 75<=coverage<=100 and number(complete) and 75<=complete<=100)
        item=dict(start=a.isoformat(),end=b.isoformat(),value=val if number(val) else None,unit=sensor['unit'],concentration_ug_m3=ug,coverage=coverage if number(coverage) else None,eligible=eligible)
        if b in output and output[b]!=item: conflicts.add(b)
        output[b]=item
    return [r for t,r in sorted(output.items()) if t not in conflicts]


def hour_bounds():
    end=datetime.now(timezone.utc).replace(minute=0,second=0,microsecond=0)
    return end-timedelta(hours=30),end


def hours(sensor,begin,end):
    data,state,age=cached(f'/sensors/{sensor["id"]}/hours',dict(datetime_from=begin.isoformat(),datetime_to=end.isoformat(),limit=100,page=1),300)
    if len(data['results'])>=100: raise HTTPException(502,'Hourly response exceeded expected size')
    return hourly_rows(data,sensor,begin,end),state,age


@router.get('/history')
@shared.cloud_deadline
def history(location_id:int=Query(...,gt=0,le=2147483647),sensor_id:int=Query(...,gt=0,le=2147483647)):
    s=station_detail(location_id); sensor=next((p for p in s['sensors'] if p['id']==sensor_id),None)
    if not sensor: raise HTTPException(404,'Sensor does not belong to this station')
    begin,end=hour_bounds(); rows,state,age=hours(sensor,begin,end)
    return dict(source=SOURCE,station=s,sensor=sensor,readings=rows,cache_status=state,cache_age_seconds=age,note='Completed provider hourly intervals; flagged or insufficient-coverage values excluded from AQI.')


def station_index(series,now):
    # Single station and unique sensor per pollutant. Do not mix timestamps or stations.
    all_times={stamp({'utc':r['end']}) for rows in series.values() for r in rows if r['eligible']}
    times=sorted((t for t in all_times if t and 0<=(now-t).total_seconds()<=10800),reverse=True)
    result=dict(time=None,pollutants=[],aqi=None,range=None,category=None,dominant=[],reason='No eligible recent aligned hourly measurements')
    if not times: return result
    at=times[0]; result['time']=at.isoformat(); parts=[]
    for pollutant,rows in series.items():
        n=8 if pollutant in ('carbon_monoxide','ozone') else 24
        lookup={stamp({'utc':r['end']}):r['concentration_ug_m3'] for r in rows if r['eligible']}
        vals=[lookup.get(at-timedelta(hours=i)) for i in range(n)]
        valid=[v for v in vals if number(v)]
        if vals[0] is None or len(valid)<(8 if n==8 else 16): continue
        avg=sum(valid)/len(valid); lo,hi=index(pollutant,avg/1000 if pollutant=='carbon_monoxide' else avg)
        parts.append(dict(pollutant=pollutant,concentration=round(avg,4),unit='µg/m³',samples=len(valid),hours=n,lower=lo,upper=hi))
    result['pollutants']=parts
    if len(parts)<3 or not any(p['pollutant'] in ('pm2_5','pm10') for p in parts):
        result['reason']='Need three eligible aligned pollutants including PM2.5 or PM10'; return result
    lo=max(p['lower'] for p in parts);hi=max(p['upper'] for p in parts)
    result.update(aqi=lo if lo==hi else None,range=[lo,hi],category=category(lo) if category(lo)==category(hi) else category(lo)+' to '+category(hi),dominant=[p['pollutant'] for p in parts if p['upper']>=lo],reason=None)
    return result


@router.get('/aqi')
@shared.cloud_deadline
def calculated(location_id:int=Query(...,gt=0,le=2147483647)):
    s=station_detail(location_id); candidates={}; excluded=[]
    for p in s['sensors']:
        k=p['pollutant']
        if k in BREAKS and mass(1,p['unit']) is not None: candidates.setdefault(k,[]).append(p)
    unique={k:ps[0] for k,ps in candidates.items() if len(ps)==1}
    excluded=[k for k,ps in candidates.items() if len(ps)>1]
    series={}; begin,end=hour_bounds()
    if len(unique)>=3 and ('pm2_5' in unique or 'pm10' in unique):
        for k,p in unique.items(): series[k],_,_=hours(p,begin,end)
    return dict(source=SOURCE,station=s,estimate=station_index(series,datetime.now(timezone.utc)),excluded_ambiguous=excluded,note='Experimental Indian-breakpoint station estimate, not official CPCB AQI. Coverage/flags and aligned completed hours required; no gas ppm conversion or upper-band extrapolation.')
