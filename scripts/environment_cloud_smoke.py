"""HTTPS-only anonymous checks against a deployed AirSense service. No secrets."""
import argparse
import sys
import re
from urllib.parse import urlsplit
import httpx


SAFE_DETAILS = frozenset({
    'OpenAQ is not configured on this server',
    'OpenAQ quota reached; retry later',
    'OpenAQ credentials or access rejected',
    'OpenAQ unavailable or invalid response',
    'OpenAQ returned an unsuccessful response',
    'OpenAQ request budget reached',
    'OpenAQ resource not found',
    'Shared environmental storage unavailable; retry later',
    'Shared environmental storage unavailable',
    'Environmental provider busy or shared budget reached',
    'Shared environmental cache write failed',
    'Provider request time budget reached; retry later',
    'No prepared satellite observations for this area and product; select a prepared location or check later',
})


def report_http_error(response):
    # Print only exact known application messages, never arbitrary response bodies.
    try:
        data = response.json() if len(response.content) <= 16384 else None
        detail = data.get('detail') if isinstance(data, dict) else None
        if isinstance(detail, str) and detail in SAFE_DETAILS:
            print('Application diagnostic:', detail)
    except (ValueError, UnicodeError):
        pass
    retry = response.headers.get('Retry-After', '')
    if re.fullmatch(r'[0-9]{1,8}', retry):
        print('Retry-After:', retry, 'seconds')


def require(ok,message):
    if not ok: raise ValueError(message)


def run(client,lat,lon,openaq=False,satellite=False,product='NO2'):
    def get(path,params=None):
        r=client.get(path,params=params);print(f'GET {path}: HTTP {r.status_code}',flush=True)
        if not r.is_success: report_http_error(r)
        r.raise_for_status();return r.json()
    point={'latitude':lat,'longitude':lon}
    ready=get('/ready');require(ready.get('status')=='ready','Cloud not ready')
    auth=get('/api/auth/status');require(auth.get('enabled') is True and auth.get('public_access') is True and auth.get('authenticated') is False,'Secure anonymous public access required')
    status=get('/api/nationwide/status');require(status.get('configured') is True and status.get('storage')=='shared-postgresql','Cloud environmental migration/storage not ready')
    estimate=get('/api/nationwide/estimate',point);require(estimate.get('type')=='model-estimated Indian-scale AQI' and estimate['current']['range'] is not None,'No usable CAMS current estimate')
    require([f['horizon_hours'] for f in estimate['forecasts']]==[1,3,6,12,24,48,72] and all(f['range'] is not None for f in estimate['forecasts']),'Forecast coverage missing')
    repeat=get('/api/nationwide/estimate',point);require(repeat.get('cache_status')=='cached','Expected shared fresh cache hit; stale response does not verify refresh')
    print('CAMS estimate:',repeat['current']['range'],'seven forecast horizons; shared cache hit.')
    status=get('/api/openaq/status');print('OpenAQ configured:',status.get('configured'))
    if openaq:
        require(status.get('configured') is True,'OpenAQ configuration unavailable')
        nearby=get('/api/openaq/nearby',point);require(bool(nearby.get('results')),'No stations returned in selected area')
        detail=get('/api/openaq/station',{'location_id':nearby['results'][0]['id']});require(bool(detail.get('readings')),'No latest station measurements returned')
        print('OpenAQ station readings:',len(detail['readings']))
    status=get('/api/satellite/status');print('Satellite configured:',status.get('configured'),'mode:',status.get('mode'))
    if satellite:
        require(status.get('configured') is True and status.get('mode')=='prepared-snapshots','Cloud snapshot mode not enabled')
        sat=get('/api/satellite/daily',dict(point,product=product));require(sat.get('cache_status')=='cached' and sat.get('unit')=='mol/m²' and len(sat.get('rows',[]))==7,'Expected a prepared current-day snapshot')
        valid=sum(row.get('status')=='available' for row in sat['rows']);require(valid>0,'Snapshot has no valid satellite observation days')
        print('Satellite prepared data:',valid,'of 7 days; no live processing.')
    for method,path in [('GET','/api/ops/provider-cache'),('POST','/api/satellite/daily'),('POST','/api/openaq/nearby'),('POST','/api/nationwide/status')]:
        r=client.request(method,path);print(f'{method} {path}: HTTP {r.status_code}');require(r.status_code in (401,403),'Unexpected private route or write access')
    print('Selected cloud environmental checks passed. Unselected optional providers were not live-tested.')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('base');p.add_argument('--latitude',type=float,default=17.385);p.add_argument('--longitude',type=float,default=78.4867);p.add_argument('--openaq',action='store_true');p.add_argument('--satellite',action='store_true');p.add_argument('--product',default='NO2',choices=['NO2','CO','SO2','O3','HCHO']);a=p.parse_args()
    url=urlsplit(a.base.rstrip('/'))
    if url.scheme!='https' or not url.hostname or url.username or url.password or url.path or url.query or url.fragment: p.error('Supply an HTTPS application origin, not credentials or a path')
    try:
        with httpx.Client(base_url=a.base.rstrip('/'),timeout=35,follow_redirects=False) as client: run(client,a.latitude,a.longitude,a.openaq,a.satellite,a.product)
        return 0
    except httpx.HTTPStatusError as e:
        print(f'Cloud smoke stopped: HTTP {e.response.status_code}. Check the stage above and respect any rate limit.');return 1
    except ValueError as e:
        # Only print our own constant messages, never provider bodies.
        print('Cloud smoke failed validation:',str(e) if type(e) is ValueError else type(e).__name__);return 1
    except (httpx.RequestError,KeyError,TypeError,AttributeError) as e:
        print('Cloud smoke stopped:',type(e).__name__);return 1

if __name__=='__main__': sys.exit(main())
