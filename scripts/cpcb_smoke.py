"""Require collected data via anonymous public endpoints; no upstream API calls."""
import argparse
import json
from urllib.request import urlopen
from urllib.parse import urlencode


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('base'); p.add_argument('--city', default='Hyderabad')
    args = p.parse_args()
    def get(path, **params):
        url = args.base.rstrip('/') + '/api/cpcb/' + path + ('?' + urlencode(params) if params else '')
        with urlopen(url, timeout=20) as r:
            return json.load(r)
    data = get('cities')
    assert args.city in data['cities'], 'Unsupported collection city'
    data = get('latest', city=args.city)
    assert data['status'] == 'available' and data['records'], 'No collected snapshot'
    assert 'aqi' not in data, 'Unexpected AQI field'
    records = data['records']; recent = [r for r in records if r['freshness']=='recent' and r['average'] is not None]
    assert recent, 'No recent numeric readings; check CPCB timestamps'
    row = recent[0]
    history = get('history',city=args.city,station_id=row['station_id'],pollutant=row['pollutant'],limit=10)
    assert history['records'], 'Collected history missing'
    print(f'{args.city}: {len(records)} records; {len(recent)} recent numeric records; {sum(r["unit"] is not None for r in records)} recognized units')
    print('CPCB anonymous read smoke passed. No official AQI inferred.')

if __name__ == '__main__': main()
