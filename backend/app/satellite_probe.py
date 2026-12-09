"""Prompt for CDSE credentials; probe or start the existing secure local server."""
import argparse
import getpass
import os
from fastapi import HTTPException
from . import satellite_api as api


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--latitude',type=float,default=17.385)
    p.add_argument('--longitude',type=float,default=78.4867)
    p.add_argument('--product',choices=list(api.PRODUCTS),default='NO2')
    p.add_argument('--serve',action='store_true')
    args=p.parse_args()
    for name,label in [('CDSE_CLIENT_ID','CDSE client ID'),('CDSE_CLIENT_SECRET','CDSE client secret')]:
        if not os.getenv(name,'').strip(): os.environ[name]=getpass.getpass(label+': ').strip()
    if not api.configured(): raise SystemExit('CDSE credentials missing or cloud mode enabled')
    if args.serve:
        if not os.getenv('OPENAQ_API_KEY','').strip(): os.environ['OPENAQ_API_KEY']=getpass.getpass('OpenAQ API key (optional; Enter to skip): ').strip()
        from .run_secure import main as serve
        serve(); return
    try:
        d=api.estimate(args.latitude,args.longitude,args.product)
        print(f'{d["product"]} | {d["unit"]} | minimum QA {d["min_qa_percent"]}% | {d["bbox"]}')
        for row in d['rows']: print(row['from'],row['status'],row['mean'],row['valid_samples'])
        print('Satellite probe succeeded; missing observations are not zero. No surface AQI calculated.')
    except HTTPException as e: raise SystemExit(f'Satellite probe HTTP {e.status_code}: {e.detail}') from None

if __name__=='__main__': main()
