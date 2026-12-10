"""Trusted offline FIRMS refresh; never execute as a public web request."""
import argparse
import getpass
import logging
import os
from fastapi import HTTPException
from . import firms_api as firms, environment_cloud as shared


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--region',action='append',choices=firms.REGIONS)
    parser.add_argument('--all',action='store_true')
    args=parser.parse_args()
    if args.all and args.region: parser.error('Use --all or --region, not both')
    regions=list(firms.REGIONS) if args.all else list(dict.fromkeys(args.region or ['Hyderabad']))
    # NASA requires its key in the URL path. Suppress HTTP client logs and traces in this dedicated CLI.
    for name in ('httpx','httpcore'):
        logging.getLogger(name).setLevel(logging.CRITICAL+1)
    key=None
    try:
        url=getpass.getpass('Restricted Neon runtime DATABASE_URL: ').strip()
        from .cloud_database import normalize_cloud_url
        if normalize_cloud_url(url).username!='airsense_runtime': raise RuntimeError('Restricted runtime role required')
        os.environ['DATABASE_URL']=url
        os.environ['AIRSENSE_CLOUD_MODE']='on'
        if not shared.storage_ready('firms'): raise RuntimeError('Apply 006_firms_provider.sql first')
        key=getpass.getpass('NASA FIRMS MAP_KEY: ').strip()
        import re
        if not re.fullmatch(r'[A-Za-z0-9]{32}',key): raise RuntimeError('Invalid FIRMS map key format')
        end=firms.end_day()
        for region in regions:
            result,state,_=shared.run('firms',firms.query(region,end),lambda:firms.fetch_snapshot(key,region,end),21600,cache_key=firms.snapshot_key(region,end))
            if state=='provider-uncached': raise RuntimeError('Snapshot not persisted')
            print(f'{region}: {result["count"]} returned detection records; {state}; UTC window {result["from_date"]} to {result["to_date_exclusive"]} (exclusive)',flush=True)
        print('FIRMS snapshot refresh complete. Counts are not unique fires or evidence of complete coverage.')
    except HTTPException as exc:
        raise SystemExit(f'FIRMS refresh stopped: HTTP {exc.status_code}: {exc.detail}') from None
    except Exception as exc:
        raise SystemExit(f'FIRMS refresh stopped ({type(exc).__name__}); check key format, restricted Neon connection and migration 006.') from None
    finally:
        key=None
        os.environ.pop('DATABASE_URL',None)

if __name__=='__main__': main()
