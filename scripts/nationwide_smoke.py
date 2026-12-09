"""Live smoke test against a running AirSense backend (no API key or login)."""
import argparse,sys
import httpx

def main():
    p=argparse.ArgumentParser();p.add_argument('base');p.add_argument('--latitude',type=float,default=17.385);p.add_argument('--longitude',type=float,default=78.4867);p.add_argument('--search',default='Warangal');a=p.parse_args()
    try:
        with httpx.Client(base_url=a.base.rstrip('/'),timeout=30) as c:
            places=c.get('/api/nationwide/search',params={'q':a.search});places.raise_for_status();print('Indian search matches:',len(places.json()['results']))
            params={'latitude':a.latitude,'longitude':a.longitude}
            r=c.get('/api/nationwide/estimate',params=params);r.raise_for_status();d=r.json()
            assert d['type']=='model-estimated Indian-scale AQI' and d['current']['range'] is not None
            assert len(d['forecasts'])==7 and all(f['range'] is not None for f in d['forecasts'])
            print('Estimated AQI:',d['current']['range'],'category:',d['current']['category'],'valid time:',d['current']['time'])
            print('First cache status:',d['cache_status'])
            r=c.get('/api/nationwide/estimate',params=params);r.raise_for_status();assert r.json()['cache_status']=='cached'
            assert c.get('/api/nationwide/estimate',params={'latitude':0,'longitude':0}).status_code==422
            print('Repeat request: cached. Invalid coordinates rejected. Seven forecast horizons available.')
            print('Nationwide anonymous smoke passed. Not official CPCB AQI.')
    except (httpx.HTTPError,AssertionError,KeyError,ValueError) as e:
        print('Nationwide smoke failed:',type(e).__name__,file=sys.stderr);return 1
    return 0
if __name__=='__main__':sys.exit(main())
