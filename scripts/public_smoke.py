"""Anonymous smoke test; no operator password or real provider calls required."""
import argparse
import json
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def run(base, origin=None, cloud=False):
    base = base.rstrip('/')
    parts = urlsplit(base)
    if parts.scheme not in {'http', 'https'} or not parts.hostname or parts.username or parts.password or parts.path or parts.query or parts.fragment:
        raise ValueError('Supply a plain application origin.')
    if cloud and parts.scheme != 'https':
        raise ValueError('Cloud smoke tests require HTTPS.')
    origin = origin or base
    opener = urllib.request.build_opener(NoRedirect())

    def request(path, method='GET', body=None, request_origin=origin):
        headers = {'Accept': 'application/json'}
        if request_origin is not None:
            headers['Origin'] = request_origin
        raw = None if body is None else json.dumps(body).encode()
        if raw is not None:
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(base + path, data=raw, headers=headers, method=method)
        try:
            response = opener.open(req, timeout=25)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            try:
                data = json.loads(response.read(2_000_000))
            except (ValueError, UnicodeError):
                data = None
            return response.code, data, response.headers

    def check(path, expected, method='GET', body=None, request_origin=origin):
        code, data, headers = request(path, method, body, request_origin)
        print(f'{method} {path}: HTTP {code}')
        if code not in (expected if isinstance(expected, tuple) else (expected,)):
            raise RuntimeError(f'Unexpected HTTP status for {path}: {code}')
        return data, headers

    if cloud:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            code, data, _ = request('/ready')
            if code == 200 and data and data.get('status') == 'ready':
                break
            if data and data.get('status') == 'error':
                raise RuntimeError('Cloud initialization failed.')
            if code != 503:
                raise RuntimeError('Unexpected readiness response.')
            time.sleep(5)
        else:
            raise RuntimeError('Cloud readiness did not complete.')

    status, headers = check('/api/auth/status', 200)
    if not status or status.get('enabled') is not True or status.get('public_access') is not True or status.get('authenticated') is not False:
        raise RuntimeError('Public access or security configuration incorrect.')
    if headers.get('Set-Cookie'):
        raise RuntimeError('Anonymous access must not create a session.')
    if headers.get('X-Content-Type-Options') != 'nosniff':
        raise RuntimeError('Security headers missing.')
    cities, _ = check('/api/cities', 200)
    if not cities or 'Delhi' not in cities.get('cities', []):
        raise RuntimeError('City list unavailable.')
    check('/api/model', 200)
    check('/api/temporal/model', 200)
    check('/api/temporal/history?limit=1&city=Delhi', 200)
    check('/api/monitoring/status', 200)
    check('/api/monitoring/logs?limit=1', 200)
    check('/api/monitoring/alerts?limit=1', 200)
    check('/api/analytics/versions', 200)
    for path in ['/api/history', '/api/ops/worker', '/api/ops/provider-cache', '/api/ops/scheduler', '/docs', '/openapi.json', '/monitoring', '/api/temporal/forecast']:
        check(path, 401)
    check('/api/monitor', 401, method='POST')
    prediction = {'city': 'Delhi', 'measurements': {'pm25': 45, 'pm10': 85, 'no2': 20, 'so2': 5, 'co': 300, 'o3': 35, 'temperature': 25, 'humidity': 60, 'wind_speed': 3, 'pressure': 1010}}
    check('/api/predict', 403, method='POST', body=prediction, request_origin='https://untrusted.invalid')
    check('/api/predict', 403, method='POST', body=prediction, request_origin=None)
    result, _ = check('/api/predict', 200, method='POST', body=prediction)
    if not result or result.get('persisted') is not False or result.get('id') is not None or not 0 <= result.get('aqi', -1) <= 500:
        raise RuntimeError('Anonymous prediction persistence contract violated.')
    if cities.get('mode') == 'live':
        result, _ = check('/api/temporal/run?city=Delhi', (200, 404), method='POST')
        if result and 'id' in result and result.get('cache_hit') is not True:
            raise RuntimeError('Forecast was not read from cache.')
    print('Public access smoke checks passed. No visitor login used.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base')
    parser.add_argument('--origin', help='Trusted browser origin, if different from API base')
    parser.add_argument('--cloud', action='store_true')
    args = parser.parse_args()
    run(args.base, args.origin, args.cloud)
