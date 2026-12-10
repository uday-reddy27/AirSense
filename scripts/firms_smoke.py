"""Read-only cloud smoke check for prepared NASA FIRMS data; no key required."""
import argparse
from urllib.parse import urlsplit
import httpx


def run(client,region):
    def get(path,**kwargs):
        r=client.get(path,**kwargs);print(f'GET {path}: HTTP {r.status_code}',flush=True)
        r.raise_for_status();return r.json()
    assert get('/ready')['status']=='ready','Application not ready'
    auth=get('/api/auth/status');assert auth.get('enabled') is True and auth.get('public_access') is True and auth.get('authenticated') is False,'Secure anonymous access required'
    status=get('/api/firms/status');assert status['configured'] and status['mode']=='prepared-snapshots' and region in status['regions'],'FIRMS not configured'
    data=get('/api/firms/snapshot',params={'region':region});assert data['region']==region and data['product']=='VIIRS_NOAA20_NRT','Unexpected snapshot'
    assert data['cache_status'] in ('cached','stale-cache') and data['count']==sum(data['confidence_counts'].values()),'Invalid snapshot metadata'
    assert len(data['detections'])==min(data['count'],data['display_limit'])<=250,'Invalid display limit'
    print(f'{region}: {data["count"]} returned detection records; {data["cache_status"]}; window {data["from_date"]} to {data["to_date_exclusive"]} exclusive')
    if data['cache_status']!='cached': raise AssertionError('Older snapshot; refresh before current-data acceptance')
    invalid=client.get('/api/firms/snapshot',params={'region':'world'});print('Invalid region: HTTP',invalid.status_code);assert invalid.status_code==422
    denied=client.post('/api/firms/snapshot');print('Anonymous write: HTTP',denied.status_code);assert denied.status_code in (401,403)
    print('FIRMS cloud snapshot smoke passed. Zero returned records is not proof of no fires.')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('base');p.add_argument('--region',default='Hyderabad');a=p.parse_args()
    url=urlsplit(a.base.rstrip('/'))
    if url.scheme!='https' or not url.hostname or url.username or url.password or url.path or url.query or url.fragment:p.error('Supply an HTTPS origin')
    try:
        with httpx.Client(base_url=a.base.rstrip('/'),timeout=35,follow_redirects=False) as client:run(client,a.region)
    except httpx.HTTPStatusError as exc:raise SystemExit(f'FIRMS smoke stopped: HTTP {exc.response.status_code}') from None
    except (AssertionError,KeyError,TypeError,ValueError,httpx.RequestError) as exc:raise SystemExit(f'FIRMS smoke failed: {type(exc).__name__}; check last stage') from None

if __name__=='__main__':main()
