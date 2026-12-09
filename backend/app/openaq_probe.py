"""Private terminal probe and optional secure local launcher. Never prints API key."""
import argparse
import getpass
import os
from fastapi import HTTPException
from . import openaq_api as api


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--latitude',type=float,default=17.385)
    p.add_argument('--longitude',type=float,default=78.4867)
    p.add_argument('--serve',action='store_true',help='Prompt for key, then start existing secure backend')
    args=p.parse_args()
    if not api.key(): os.environ['OPENAQ_API_KEY']=getpass.getpass('OpenAQ API key: ').strip()
    if not api.key(): raise SystemExit('OpenAQ key required')
    if args.serve:
        from .run_secure import main as serve
        serve();return
    if not (6<=args.latitude<=38 and 67<=args.longitude<=98): raise SystemExit('Invalid India-region coordinates')
    try:
        d=api.nearby(args.latitude,args.longitude)
        print(f'OpenAQ station discovery successful. Returned {len(d["results"])} station(s); partial={d["partial"]}.')
        for s in d['results'][:10]:
            print(f'{s["id"]}: {s["name"]} | {s["distance_km"]} km | {s["provider"]} | {s["freshness"]}')
        if d['results']:
            r=api.readings(d['results'][0]['id'])
            print(f'Nearest returned station: {len(r["readings"])} latest sensor record(s).')
    except HTTPException as e: raise SystemExit(f'OpenAQ probe HTTP {e.status_code}: {e.detail}') from None


if __name__=='__main__': main()
