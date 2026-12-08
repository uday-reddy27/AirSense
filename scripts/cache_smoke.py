"""Verify anonymous live observation caching without credentials."""
import argparse
import json
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener
from public_smoke import NoRedirect


def run(base, city, origin):
    base = base.rstrip('/')
    parts = urlsplit(base)
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password or parts.path or parts.query or parts.fragment:
        raise ValueError('Supply a plain application origin.')
    opener = build_opener(NoRedirect())
    def get(path):
        req = Request(base+path, headers={'Accept':'application/json','Origin':origin or base})
        try:
            response = opener.open(req, timeout=90)
        except HTTPError as exc:
            response = exc
        with response:
            data = json.loads(response.read(1_000_000))
            return response.code, data
    code, state = get('/api/auth/status')
    if code != 200 or not state.get('public_access') or state.get('authenticated') or not state.get('enabled'):
        raise RuntimeError('Secure public access is not active.')
    path = '/api/observations?' + urlencode({'city':city})
    code, first = get(path)
    if code != 200 or first.get('cache_status') not in ('provider','fresh-cache'):
        raise RuntimeError(f'First observation unavailable, stale or not in live cache mode (HTTP {code}).')
    code, second = get(path)
    if code != 200 or second.get('cache_status') != 'fresh-cache':
        raise RuntimeError(f'Second observation was not a fresh cache hit (HTTP {code}).')
    if first['observed_at'] != second['observed_at'] or first['measurements'] != second['measurements']:
        raise RuntimeError('Cached observation changed unexpectedly; retry outside TTL boundary.')
    if get('/api/ops/provider-cache')[0] != 401:
        raise RuntimeError('Private cache metrics endpoint is not protected.')
    print('First request:',first['cache_status'])
    print('Second request:',second['cache_status'])
    print('Observed at:',second['observed_at'])
    print('Private metrics protected: HTTP 401')
    print('V2.2 cache smoke checks passed.')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base')
    parser.add_argument('--city',default='Hyderabad,IN')
    parser.add_argument('--origin')
    args=parser.parse_args()
    run(args.base,args.city,args.origin)
