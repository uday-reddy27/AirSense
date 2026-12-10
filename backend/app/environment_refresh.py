"""Trusted offline satellite refresh. Run outside the AppSail request lifecycle.
Prompts for restricted Neon runtime connection and CDSE OAuth credentials.
No credentials in CLI arguments, output or files. No schema changes.
"""
import argparse
import getpass
import os
from datetime import datetime, timezone

from fastapi import HTTPException
from . import satellite_api as satellite
from . import environment_cloud as shared

CITIES={'Hyderabad':(17.385,78.4867),'Delhi':(28.6139,77.209),'Mumbai':(19.076,72.8777),
        'Bengaluru':(12.9716,77.5946),'Chennai':(13.0827,80.2707),'Kolkata':(22.5726,88.3639)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--city',choices=CITIES,action='append')
    p.add_argument('--latitude',type=float)
    p.add_argument('--longitude',type=float)
    p.add_argument('--product',choices=satellite.PRODUCTS,default='NO2')
    a=p.parse_args()
    if (a.latitude is None)!=(a.longitude is None) or (a.city and a.latitude is not None): p.error('Use city options or one coordinate pair')
    selections=[(n,*CITIES[n]) for n in dict.fromkeys(a.city or ['Hyderabad'])] if a.latitude is None else [('Selected area',a.latitude,a.longitude)]
    try:
        selections=[(name,satellite.bounds(lat,lon)) for name,lat,lon in selections]
        # Always ask: a Compose DATABASE_URL can point to a different, local database.
        url=getpass.getpass('Restricted Neon runtime DATABASE_URL: ').strip()
        from .cloud_database import normalize_cloud_url
        normalized=normalize_cloud_url(url)
        if normalized.username!='airsense_runtime': raise RuntimeError('Restricted runtime role required')
        os.environ['DATABASE_URL']=url
        os.environ['AIRSENSE_CLOUD_MODE']='on'
        for key,label in [('CDSE_CLIENT_ID','CDSE client ID'),('CDSE_CLIENT_SECRET','CDSE client secret')]:
            os.environ[key]=getpass.getpass(label+': ').strip()
            if not os.environ[key]: raise RuntimeError('Credentials required')
        if not shared.storage_ready('satellite'): raise RuntimeError('Shared storage not ready')
        for name,box in selections:
            end=datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
            data,state,age=shared.run('satellite',[box,a.product,end.date().isoformat()],lambda:satellite.fetch_statistics(box,a.product,end),21600)
            if state=='provider-uncached': raise RuntimeError('Snapshot not persisted')
            valid=sum(row['status']=='available' for row in data['rows'])
            print(f'{name}: {a.product}; {state}; {valid}/7 available days; snapshot end {end.date()} UTC',flush=True)
            if not valid: print('No valid observations returned; missing is not zero.',flush=True)
        print('Satellite snapshot refresh complete. Cloud public reads do not invoke Copernicus.')
    except HTTPException as e:
        raise SystemExit(f'Refresh stopped: HTTP {e.status_code}: {e.detail}') from None
    except Exception as e:
        raise SystemExit(f'Refresh stopped ({type(e).__name__}); check restricted Neon connection, credentials and migration.') from None
    finally:
        for key in ('DATABASE_URL','CDSE_CLIENT_ID','CDSE_CLIENT_SECRET'): os.environ.pop(key,None)

if __name__=='__main__': main()
