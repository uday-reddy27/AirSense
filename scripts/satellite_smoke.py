"""Live satellite read-only smoke test; never prints credentials."""
import argparse
import httpx


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('base');p.add_argument('--latitude',type=float,default=17.385);p.add_argument('--longitude',type=float,default=78.4867);p.add_argument('--product',default='NO2',choices=['NO2','CO','SO2','O3','HCHO']);args=p.parse_args()
    base=args.base.rstrip('/')+'/api/satellite';params={'latitude':args.latitude,'longitude':args.longitude,'product':args.product}
    try:
        with httpx.Client(timeout=110,follow_redirects=False) as client:
            r=client.get(base+'/status');print('Status HTTP',r.status_code);r.raise_for_status()
            if not r.json().get('configured'):raise SystemExit('Satellite is not configured; use satellite_probe --serve locally or enable and prepare cloud snapshots.')
            for i in range(2):
                r=client.get(base+'/daily',params=params);print('Daily HTTP',r.status_code);r.raise_for_status();d=r.json()
                if d.get('unit')!='mol/m²' or len(d.get('rows',[]))!=7 or d.get('product')!=args.product:raise SystemExit('Unexpected satellite schema')
                if i==1 and d.get('cache_status')!='cached':raise SystemExit('Expected cached response')
                print('Cache:',d.get('cache_status'),'Available UTC days:',sum(x.get('status')=='available' for x in d['rows']))
            r=client.post(base+'/daily');print('Anonymous write HTTP',r.status_code)
            if r.status_code not in (401,403):raise SystemExit('Anonymous write protection failed')
        print('Satellite smoke passed. A successful empty response is not proof of observations; verify available days above.')
    except (httpx.HTTPError,ValueError,KeyError,TypeError) as e:
        print('Satellite smoke failed:',type(e).__name__);raise SystemExit(1) from None

if __name__=='__main__':main()
