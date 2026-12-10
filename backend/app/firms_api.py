"""Prepared NASA FIRMS NOAA-20 VIIRS detections. Public reads never contact NASA."""
import csv
import io
import math
import os
import re
from datetime import datetime, timedelta, timezone, date
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from . import environment_cloud as shared

router = APIRouter(prefix='/api/firms', tags=['Fire and thermal anomalies'])
SOURCE = 'NASA FIRMS / VIIRS NOAA-20 NRT'
PRODUCT = 'VIIRS_NOAA20_NRT'
URL = 'https://firms.modaps.eosdis.nasa.gov/api/area/csv'
REGIONS = {'Hyderabad':(17.385,78.4867),'Delhi':(28.6139,77.209),
           'Mumbai':(19.076,72.8777),'Bengaluru':(12.9716,77.5946),
           'Chennai':(13.0827,80.2707),'Kolkata':(22.5726,88.3639),
           'Warangal':(17.9689,79.5941)}
Region = Literal['Hyderabad','Delhi','Mumbai','Bengaluru','Chennai','Kolkata','Warangal']
MAX_BODY = 2_000_000
MAX_ROWS = 10_000
DISPLAY_LIMIT = 250
MAX_AGE = 72*3600
NOTE = ('Satellite fire/thermal anomaly detection records, not unique fires, burned area, '
        'smoke transport or surface AQI. Missing detections do not establish absence of fires. '
        'Not for emergency decisions. Counts reflect returned records, not complete satellite coverage.')
REQUIRED = {'latitude','longitude','acq_date','acq_time','confidence','frp','daynight'}


def bbox(region):
    lat, lon = REGIONS[region]
    return [round(lon-.5,3),round(lat-.5,3),round(lon+.5,3),round(lat+.5,3)]


def end_day():
    return datetime.now(timezone.utc).date()


def query(region,end):
    return ['firms-v1',PRODUCT,region,bbox(region),end.isoformat()]


def snapshot_key(region,end):
    # Reserve three rotating date slots for each of the seven fixed regions.
    # The rest of the digest still identifies the full query; no cross-region eviction.
    slot=list(REGIONS).index(region)*3+end.toordinal()%3
    return f"{slot:08x}"+shared.key_for(query(region,end))[8:]


def parse_csv(body,region,end):
    """Reject malformed or inconsistent payloads; never turn a provider error into zero detections."""
    if not isinstance(body,bytes) or len(body)>MAX_BODY:
        raise ValueError('CSV response too large or invalid')
    box=bbox(region); start=end-timedelta(days=2)
    try:
        reader=csv.DictReader(io.StringIO(body.decode('utf-8-sig'),newline=''),strict=True)
        fields=reader.fieldnames or []
        if not REQUIRED.issubset(fields) or len(fields)!=len(set(fields)):
            raise ValueError('Unrecognized CSV header')
        records={}
        for i,row in enumerate(reader):
            if i>=MAX_ROWS or None in row or any(row.get(k) is None for k in REQUIRED):
                raise ValueError('CSV row limit or shape')
            lat,lon=float(row['latitude']),float(row['longitude'])
            if not math.isfinite(lat) or not math.isfinite(lon) or not (box[0]<=lon<=box[2] and box[1]<=lat<=box[3]):
                raise ValueError('Detection outside requested area')
            day=date.fromisoformat(row['acq_date']); raw=row['acq_time'].strip()
            if not start<=day<end or not re.fullmatch(r'[0-9]{1,4}',raw):
                raise ValueError('Invalid acquisition time')
            raw=raw.zfill(4); stamp=datetime(day.year,day.month,day.day,int(raw[:2]),int(raw[2:]),tzinfo=timezone.utc).isoformat()
            confidence=row['confidence'].strip().lower(); light=row['daynight'].strip().upper()
            if confidence not in ('l','n','h') or light not in ('D','N'):
                raise ValueError('Invalid detection classification')
            raw_frp=row['frp'].strip(); frp=float(raw_frp) if raw_frp else None
            if frp is not None and (not math.isfinite(frp) or frp<0):
                # Invalid/unavailable FRP must not become a zero-power estimate.
                frp=None
            point={'latitude':lat,'longitude':lon,'acquired_at':stamp,'confidence':confidence,'frp_mw':frp,'daynight':light}
            identity=(stamp,lat,lon)
            if identity in records and records[identity]!=point:
                raise ValueError('Conflicting duplicate detection')
            records[identity]=point
        ordered=sorted(records.values(),key=lambda p:(p['acquired_at'],p['latitude'],p['longitude']),reverse=True)
    except (csv.Error, UnicodeError, TypeError, KeyError, OverflowError, ValueError):
        raise ValueError('Invalid FIRMS CSV response') from None
    counts={c:sum(p['confidence']==c for p in ordered) for c in ('l','n','h')}
    return {'source':SOURCE,'product':PRODUCT,'region':region,'bbox':box,
            'from_date':start.isoformat(),'to_date_exclusive':end.isoformat(),
            'retrieved_at':datetime.now(timezone.utc).isoformat(),
            'count':len(ordered),'confidence_counts':counts,'detections':ordered[:DISPLAY_LIMIT],
            'display_limit':DISPLAY_LIMIT,'truncated':len(ordered)>DISPLAY_LIMIT,'note':NOTE}


def fetch_snapshot(key,region,end):
    """Offline only. The secret is in NASA's URL path; never log requests or exception URLs."""
    if not re.fullmatch(r'[A-Za-z0-9]{32}',key):
        raise HTTPException(422,'Invalid FIRMS map key format')
    area=','.join(str(v) for v in bbox(region))
    url=f'{URL}/{key}/{PRODUCT}/{area}/2/{(end-timedelta(days=2)).isoformat()}'
    try:
        with httpx.Client(timeout=httpx.Timeout(25,connect=8),follow_redirects=False) as client:
            with client.stream('GET',url,headers={'Accept':'text/csv'}) as response:
                response.raise_for_status()
                body=bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body)>MAX_BODY: raise ValueError('Body limit')
        return parse_csv(bytes(body),region,end)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code==429:
            raise HTTPException(503,'FIRMS quota reached; retry later',headers={'Retry-After':'300'}) from None
        if exc.response.status_code in (401,403):
            raise HTTPException(503,'FIRMS credentials or access rejected') from None
        raise HTTPException(502,'FIRMS request unsuccessful') from None
    except (httpx.RequestError,ValueError):
        raise HTTPException(503,'FIRMS unavailable or invalid CSV response') from None


def enabled():
    return os.getenv('AIRSENSE_FIRMS_ENABLED','off').strip().lower()=='on'


@router.get('/status')
def status():
    return {'configured':enabled() and shared.storage_ready('firms'),'mode':'prepared-snapshots',
            'regions':list(REGIONS),'source':SOURCE,'note':'Storage readiness only; no NASA request performed.'}


@router.get('/snapshot')
def snapshot(region:Region='Hyderabad'):
    if not enabled(): raise HTTPException(503,'FIRMS snapshots are disabled on this server')
    end=end_day()
    try:
        db=shared.store()
        for offset in range(3):
            old=db.get('firms',snapshot_key(region,end-timedelta(days=offset)))
            if old and 0<=old[1]<=MAX_AGE:
                return dict(old[0],cache_status='cached' if offset==0 and old[1]<21600 else 'stale-cache',cache_age_seconds=int(old[1]))
    except Exception:
        raise HTTPException(503,'Shared environmental storage unavailable') from None
    raise HTTPException(503,'No prepared FIRMS observations for this region; check later')
