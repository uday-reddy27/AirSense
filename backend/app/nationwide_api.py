"""Independent, bounded CAMS and geocoding service; no CPCB dependency."""
from datetime import datetime, timedelta, timezone
from collections import OrderedDict, deque
from threading import Lock, BoundedSemaphore
from time import monotonic, time
from math import isfinite
import httpx
import json
from fastapi import APIRouter, HTTPException, Query
from . import environment_cloud as shared
from .national_aqi import KEYS, number, parse_hourly, estimate

router=APIRouter(prefix='/api/nationwide',tags=['Nationwide model estimates'])
AIR='https://air-quality-api.open-meteo.com/v1/air-quality'
GEO='https://geocoding-api.open-meteo.com/v1/search'
# Separate from OpenWeather quota. Local/process-only conservative budgets.
LOCK=Lock(); ACTIVE=BoundedSemaphore(4); CACHE=OrderedDict(); EVENTS=deque(); DAY=-1; COUNT=0; BLOCK=0
STRIPES=[Lock() for _ in range(64)]

def get_json(url,params):
    with httpx.Client(timeout=shared.provider_timeout(12,5),follow_redirects=False) as client:
        with client.stream('GET',url,params=params) as r:
            r.raise_for_status()
            body=bytearray()
            for chunk in r.iter_bytes():
                shared.check_deadline()
                body.extend(chunk)
                if len(body)>500_000: raise ValueError('Oversized provider response')
        data=json.loads(body)
        if not isinstance(data,dict) or data.get('error'): raise ValueError('Invalid provider response')
        return data

def cached(key, loader, ttl, stale):
    global DAY, COUNT, BLOCK
    if shared.enabled():
        def load():
            try:
                data=loader()
                if key[0]=='air':
                    rows,a,b=data
                    return {'rows':{t.isoformat():v for t,v in rows.items()},'latitude':a,'longitude':b}
                return data
            except httpx.HTTPStatusError as e:
                if e.response.status_code==429: raise HTTPException(503,'CAMS quota reached',headers={'Retry-After':'300'}) from None
                if e.response.status_code<500: raise HTTPException(424,'Provider rejected request') from None
                raise HTTPException(502,'Atmospheric provider unavailable') from None
            except (httpx.RequestError,ValueError,KeyError,TypeError,OverflowError):
                raise HTTPException(502,'Atmospheric provider unavailable') from None
        data,status,age=shared.run('cams',key,load,ttl,stale)
        if key[0]=='air':
            data=({datetime.fromisoformat(t):v for t,v in data['rows'].items()},data['latitude'],data['longitude'])
        return data,status,age
    # Striped locks bound memory and coalesce identical requests within a process.
    with STRIPES[hash(key)%len(STRIPES)]:
        with LOCK:
            now=monotonic(); old=CACHE.get(key)
            if old and now-old[0]<ttl:
                CACHE.move_to_end(key); return old[1], 'cached', int(now-old[0])
            day=int(time()//86400)
            if day!=DAY: DAY,COUNT=day,0
            while EVENTS and EVENTS[0]<=now-60: EVENTS.popleft()
            allowed=COUNT<300 and len(EVENTS)<12 and now>=BLOCK
            if allowed and ACTIVE.acquire(blocking=False):
                COUNT+=1; EVENTS.append(now)
            else: allowed=False
        if allowed:
            try:
                data=loader()
                with LOCK:
                    CACHE[key]=(monotonic(),data); CACHE.move_to_end(key)
                    while len(CACHE)>256: CACHE.popitem(last=False)
                return data,'provider',0
            except httpx.HTTPStatusError as e:
                if e.response.status_code==429:
                    with LOCK: BLOCK=max(BLOCK,monotonic()+300)
                elif e.response.status_code<500: raise HTTPException(502,'Provider rejected request') from None
            except (httpx.RequestError,ValueError,KeyError,TypeError,OverflowError): pass
            finally: ACTIVE.release()
        if old and monotonic()-old[0]<=stale: return old[1],'stale-cache',int(monotonic()-old[0])
        raise HTTPException(503,'Atmospheric provider unavailable or request budget reached',headers={'Retry-After':'60'})

def load_air(lat,lon):
    payload=get_json(AIR,dict(latitude=lat,longitude=lon,hourly=','.join(KEYS),past_days=2,forecast_days=4,domains='cams_global',timezone='GMT'))
    if payload.get('utc_offset_seconds') != 0: raise ValueError('Expected UTC provider response')
    rows=parse_hourly(payload)
    a,b=payload['latitude'],payload['longitude']
    if not isinstance(a,(int,float)) or not isinstance(b,(int,float)) or not isfinite(a) or not isfinite(b) or abs(a-lat)>2 or abs(b-lon)>2: raise ValueError('Invalid model coordinates')
    return rows,a,b

@router.get('/status')
def status():
    return {'configured':not shared.enabled() or shared.storage_ready('cams'),
            'storage':'shared-postgresql' if shared.enabled() else 'local-memory',
            'note':'Storage readiness only; no upstream request performed'}

@router.get('/estimate')
@shared.cloud_deadline
def local_estimate(latitude:float=Query(...,ge=6,le=38),longitude:float=Query(...,ge=67,le=98)):
    # Bounding rectangle, not a legal national border check. Round cache keys only.
    if not isfinite(latitude) or not isfinite(longitude): raise HTTPException(422,'Invalid coordinates')
    lat,lon=round(latitude,1),round(longitude,1)
    (rows,a,b),status,age=cached(('air',lat,lon),lambda:load_air(lat,lon),900,7200)
    now=datetime.now(timezone.utc).replace(minute=0,second=0,microsecond=0)
    if now not in rows: raise HTTPException(503,'Current model hour missing')
    current=estimate(rows,now)
    forecasts=[dict(horizon_hours=h,**estimate(rows,now+timedelta(hours=h))) for h in (1,3,6,12,24,48,72)]
    return dict(source='Open-Meteo / CAMS Global',type='model-estimated Indian-scale AQI',resolution_km=45,
                requested={'latitude':latitude,'longitude':longitude},query={'latitude':lat,'longitude':lon},model_grid={'latitude':a,'longitude':b},
                cache_status=status,cache_age_seconds=age,current=current,forecasts=forecasts,
                current_concentrations=rows[now],missing_pollutants=['ammonia','lead'],
                note='Not official CPCB AQI or street-level measurements. Rolling 24h / 8h model concentrations. Forecasts are CAMS-based, not AirSense XGBoost. Model run time not supplied.')

def load_places(q):
    data=get_json(GEO,dict(name=q,count=10,countryCode='IN',language='en',format='json'))
    rows=data.get('results',[])
    if not isinstance(rows,list): raise ValueError('Invalid search response')
    return [dict(name=str(r.get('name',''))[:120],state=str(r.get('admin1',''))[:120],latitude=r['latitude'],longitude=r['longitude'])
            for r in rows if isinstance(r,dict) and r.get('country_code')=='IN' and number(r.get('latitude')) and number(r.get('longitude')) and 6<=r['latitude']<=38 and 67<=r['longitude']<=98][:10]

@router.get('/search')
@shared.cloud_deadline
def search(q:str=Query(...,min_length=2,max_length=80)):
    q=' '.join(q.split())
    if len(q)<2: raise HTTPException(422,'Enter a place name')
    data,status,age=cached(('geo',q.casefold()),lambda:load_places(q),86400,172800)
    return dict(results=data,cache_status=status,cache_age_seconds=age)
