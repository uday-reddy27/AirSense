"""Optional Sentinel-5P area statistics; never convert column values to surface AQI."""
import os
import json
import math
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from threading import Lock
from time import monotonic
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Query

from . import environment_cloud as shared

router = APIRouter(prefix='/api/satellite', tags=['Satellite observations'])
TOKEN_URL = 'https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token'
STATS_URL = 'https://sh.dataspace.copernicus.eu/statistics/v1'
PRODUCTS = {'NO2': ('Tropospheric nitrogen dioxide column',75), 'CO': ('Total carbon monoxide column',50), 'SO2': ('Total sulphur dioxide column',50), 'O3': ('Total ozone column',50), 'HCHO': ('Tropospheric formaldehyde column',50)}
SOURCE = 'Contains modified Copernicus Sentinel-5P data, processed by Sentinel Hub / AirSense'
LOCK = Lock()
CACHE = OrderedDict()
TOKEN = None
DAY, MONTH, DAILY, MONTHLY, BLOCK = None, None, 0, 0, 0


def configured():
    if shared.enabled(): return shared.satellite_enabled()
    return bool(os.getenv('CDSE_CLIENT_ID','').strip() and os.getenv('CDSE_CLIENT_SECRET','').strip())


def request(url, **kwargs):
    try:
        with httpx.Client(timeout=httpx.Timeout(45, connect=8), follow_redirects=False) as client:
            with client.stream('POST', url, **kwargs) as response:
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body)>500_000: raise ValueError('response too large')
        result=json.loads(body)
        if not isinstance(result,dict): raise ValueError('invalid response')
        return result
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code==429:
            global BLOCK
            BLOCK=max(BLOCK,monotonic()+300)
            raise HTTPException(503,'Copernicus quota reached; retry later',headers={'Retry-After':'300'}) from None
        if exc.response.status_code in (401,403):
            raise HTTPException(503,'Copernicus credentials or access rejected') from None
        raise HTTPException(502,'Copernicus request unsuccessful') from None
    except (httpx.RequestError, ValueError, TypeError, OverflowError):
        raise HTTPException(503,'Copernicus unavailable or invalid response') from None


def access_token():
    global TOKEN
    if TOKEN and monotonic()<TOKEN[1]: return TOKEN[0]
    data=request(TOKEN_URL,data={'grant_type':'client_credentials','client_id':os.environ['CDSE_CLIENT_ID'].strip(),'client_secret':os.environ['CDSE_CLIENT_SECRET'].strip()})
    token, expires=data.get('access_token'),data.get('expires_in')
    if not isinstance(token,str) or not token or type(expires) is not int or expires<=30:
        raise HTTPException(502,'Invalid Copernicus authentication response')
    TOKEN=(token,monotonic()+min(expires-30,3600))
    return token


def utc(t): return t.isoformat().replace('+00:00','Z')


def bounds(lat, lon):
    if not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in (lat,lon)) or not (6<=lat<=38 and 67<=lon<=98):
        raise HTTPException(422,'Outside supported India-region coordinates')
    a,b=round(lat,1),round(lon,1)
    return [round(b-.1,3),round(a-.1,3),round(b+.1,3),round(a+.1,3)]


def payload(box, product, end):
    if product not in PRODUCTS: raise HTTPException(422,'Unknown satellite product')
    start=end-timedelta(days=7)
    # One product per request. ORBIT mosaicking averages available observations in each UTC day.
    script=f'''//VERSION=3
function setup() {{ return {{input:["{product}","dataMask"], output:[{{id:"default",bands:1,sampleType:"FLOAT32"}},{{id:"dataMask",bands:1}}],mosaicking:"ORBIT"}}; }}
function evaluatePixel(samples) {{ const valid=samples.filter(s=>s.dataMask===1 && Number.isFinite(s.{product})); return {{default:[valid.length ? valid.reduce((a,s)=>a+s.{product},0)/valid.length : 0],dataMask:[valid.length ? 1 : 0]}}; }}'''
    return {'input':{'bounds':{'bbox':box,'properties':{'crs':'http://www.opengis.net/def/crs/OGC/1.3/CRS84'}},'data':[{'type':'sentinel-5p-l2','dataFilter':{'mosaickingOrder':'mostRecent'},'processing':{'minQa':PRODUCTS[product][1],'upsampling':'NEAREST'}}]},'aggregation':{'timeRange':{'from':utc(start),'to':utc(end)},'aggregationInterval':{'of':'P1D'},'width':5,'height':5,'evalscript':script}}


def parse(data,end):
    rows=data.get('data')
    if data.get('status') not in (None,'OK') or not isinstance(rows,list) or len(rows)>7:
        raise HTTPException(502,'Invalid satellite statistics response')
    expected={utc(end-timedelta(days=i)):utc(end-timedelta(days=i-1)) for i in range(1,8)}
    # Compare parsed dates rather than provider-specific UTC formatting.
    expected={datetime.fromisoformat(k.replace('Z','+00:00')):datetime.fromisoformat(v.replace('Z','+00:00')) for k,v in expected.items()}
    out={}
    try:
        for row in rows:
            a=datetime.fromisoformat(row['interval']['from'].replace('Z','+00:00')); b=datetime.fromisoformat(row['interval']['to'].replace('Z','+00:00'))
            if a not in expected or expected[a]!=b or a in out: raise ValueError('unexpected interval')
            if row.get('error'): raise ValueError('provider interval error')
            bands=row['outputs']['default']['bands']; stat=next(iter(bands.values()))['stats']
            total,missing=stat['sampleCount'],stat['noDataCount']
            if type(total) is not int or type(missing) is not int or not 0<=missing<=total<=25: raise ValueError('invalid counts')
            valid=total-missing
            vals=[stat.get(k) for k in ('mean','min','max')]
            if valid and (not all(type(x) in (int,float) and math.isfinite(x) for x in vals) or not vals[1]<=vals[0]<=vals[2]): raise ValueError('invalid statistic')
            # Negative retrievals can be scientifically meaningful; do not clamp them to zero.
            out[a]={'from':utc(a),'to':utc(b),'mean':vals[0] if valid else None,'min':vals[1] if valid else None,'max':vals[2] if valid else None,'valid_samples':valid,'sample_count':total,'status':'available' if valid else 'no_data'}
    except (KeyError,TypeError,ValueError,AttributeError,StopIteration,OverflowError):
        raise HTTPException(502,'Invalid satellite interval statistics') from None
    return [out.get(a,{'from':utc(a),'to':utc(expected[a]),'mean':None,'min':None,'max':None,'valid_samples':None,'sample_count':None,'status':'not_returned'}) for a in sorted(expected)]


def fetch_statistics(box,product,end):
    token=access_token()
    data=request(STATS_URL,json=payload(box,product,end),headers={'Authorization':'Bearer '+token,'Accept':'application/json'})
    return {'source':SOURCE,'product':product,'description':PRODUCTS[product][0],'unit':'mol/m²','min_qa_percent':PRODUCTS[product][1],'bbox':box,'rows':parse(data,end),'retrieved_at':utc(datetime.now(timezone.utc)),'note':'Daily UTC area statistics of satellite atmospheric columns, not surface concentration, AQI, independent native pixel counts or exact acquisition timestamps.'}


def estimate(lat,lon,product):
    global DAY,MONTH,DAILY,MONTHLY
    if not configured(): raise HTTPException(503,'Satellite service is not configured or is disabled in cloud mode')
    box=bounds(lat,lon)
    if product not in PRODUCTS: raise HTTPException(422,'Unknown satellite product')
    now=datetime.now(timezone.utc); end=now.replace(hour=0,minute=0,second=0,microsecond=0)
    if shared.enabled():
        queries=[[box,product,(end-timedelta(days=i)).date().isoformat()] for i in range(3)]
        result,state,age=shared.read_only('satellite',queries,72*3600)
        return dict(result,cache_status=state,cache_age_seconds=age)
    key=(tuple(box),product,end.date())
    if not LOCK.acquire(blocking=False): raise HTTPException(503,'Satellite service busy; retry later',headers={'Retry-After':'10'})
    try:
        cached=CACHE.get(key)
        if cached and monotonic()-cached[0]<21600:
            CACHE.move_to_end(key); return dict(cached[1],cache_status='cached',cache_age_seconds=int(monotonic()-cached[0]))
        if DAY!=now.date(): DAY=now.date(); DAILY=0
        if MONTH!=(now.year,now.month): MONTH=(now.year,now.month); MONTHLY=0
        if monotonic()<BLOCK or DAILY>=20 or MONTHLY>=120: raise HTTPException(503,'Local satellite request budget reached; retry later')
        DAILY+=1; MONTHLY+=1
        result=dict(fetch_statistics(box,product,end),cache_status='provider',cache_age_seconds=0)
        CACHE[key]=(monotonic(),result); CACHE.move_to_end(key)
        while len(CACHE)>96: CACHE.popitem(last=False)
        return result
    finally: LOCK.release()


@router.get('/status')
def status():
    ready=configured() and (not shared.enabled() or shared.storage_ready('satellite'))
    return {'configured':ready,'products':list(PRODUCTS),'source':SOURCE,'cloud_enabled':shared.enabled() and ready,'mode':'prepared-snapshots' if shared.enabled() else 'local-processing'}


@router.get('/daily')
def daily(latitude:float=Query(ge=6,le=38),longitude:float=Query(ge=67,le=98),product:Literal['NO2','CO','SO2','O3','HCHO']='NO2'):
    return estimate(latitude,longitude,product)
