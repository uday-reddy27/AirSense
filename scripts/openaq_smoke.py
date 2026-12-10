"""Read-only local AirSense smoke test. No provider credentials required here."""
import argparse
import sys
import httpx


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('base');p.add_argument('--latitude',type=float,default=17.385);p.add_argument('--longitude',type=float,default=78.4867)
    p.add_argument('--aqi',action='store_true',help='Also query all eligible station sensors (extra provider requests)')
    a=p.parse_args();base=a.base.rstrip('/')
    try:
        with httpx.Client(timeout=120,follow_redirects=False) as client:
            def get(path,params=None):
                r=client.get(base+'/api/openaq/'+path,params=params);print(f'{path}: HTTP {r.status_code}');r.raise_for_status();return r.json()
            status=get('status');
            if not status.get('configured'): print('OpenAQ not configured. Check server configuration and shared storage.');return 2
            d=get('nearby',{'latitude':a.latitude,'longitude':a.longitude})
            print(f'{len(d["results"])} station(s); partial={d["partial"]}; cache={d["cache_status"]}')
            if not d['results']: print('Discovery succeeded but no stations returned. Live measurements unverified.');return 2
            s=d['results'][0];i=s['id'];print(f'Selected station: {i} {s["name"]}')
            latest=get('station',{'location_id':i});print(f'{len(latest["readings"])} latest reading(s)')
            if not latest['readings']: print('No latest readings returned.');return 2
            sensor=latest['readings'][0]['id'];h=get('history',{'location_id':i,'sensor_id':sensor});print(f'{len(h["readings"])} completed hourly intervals; {sum(r["eligible"] for r in h["readings"])} eligible')
            if a.aqi:
                q=get('aqi',{'location_id':i})['estimate'];print(f'Station AQI range: {q["range"]}; reason: {q["reason"]}; not official CPCB AQI')
            r=client.post(base+'/api/openaq/nearby');print(f'Anonymous write: HTTP {r.status_code}')
            if r.status_code not in (401,403): print('Security verification failed');return 1
            print('OpenAQ anonymous station-read smoke passed. History/AQI availability depends on data.');return 0
    except httpx.HTTPStatusError as e:
        print(f'Smoke stopped: HTTP {e.response.status_code}; Retry-After={e.response.headers.get("Retry-After","not supplied")}');return 1
    except (httpx.RequestError,ValueError,KeyError,TypeError) as e:
        print(f'Smoke stopped: {type(e).__name__}');return 1


if __name__=='__main__':sys.exit(main())
