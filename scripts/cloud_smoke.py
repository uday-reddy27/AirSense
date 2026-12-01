"""Read-only application smoke test (except temporary auth session)."""
import argparse
import getpass
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def run(origin):
    parsed = urlsplit(origin)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or origin != 'https://' + parsed.netloc:
        raise ValueError('Supply the exact HTTPS origin, without a trailing slash')
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPCookieProcessor(jar))
    def request(path, method='GET', body=None):
        headers = {'Accept': 'application/json', 'Origin': origin}
        data = None
        if body is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(body).encode()
        req = urllib.request.Request(origin + path, data=data, headers=headers, method=method)
        try:
            response = opener.open(req, timeout=25)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            raw = response.read(2_000_000)
            try:
                payload = json.loads(raw)
            except (ValueError, UnicodeError):
                payload = None
            return response.code, payload, response.headers
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        code, data, _ = request('/ready')
        if not isinstance(data, dict) or data.get('runtime_version') != '13.6.0':
            raise RuntimeError('Wrong runtime version or non-JSON readiness response')
        print('Readiness:', code, data.get('status'), 'instance:', data.get('instance_id'))
        if code == 200 and data.get('status') == 'ready':
            break
        if data.get('status') == 'error':
            raise RuntimeError('Cloud initialization failed; inspect Catalyst logs')
        if code != 503:
            raise RuntimeError('Unexpected readiness status')
        time.sleep(5)
    else:
        raise RuntimeError('Readiness did not complete within polling window')
    def check(path, expected, method='GET', body=None):
        code, data, headers = request(path, method, body)
        print(method, path, 'HTTP', code)
        if code != expected:
            raise RuntimeError('Unexpected HTTP status: ' + path)
        return data, headers
    health, _ = check('/api/health', 200)
    if not isinstance(health, dict) or health.get('status') != 'ok':
        raise RuntimeError('Unexpected application health result')
    status, _ = check('/api/auth/status', 200)
    if not isinstance(status, dict) or status.get('enabled') is not True or status.get('authenticated') is not False:
        raise RuntimeError('Security must be enabled and initially unauthenticated')
    check('/api/temporal/model', 401)
    password = getpass.getpass('AirSense operator password: ')
    logged_in = False
    try:
        result, headers = check('/api/auth/login', 200, 'POST', {'password': password})
        logged_in = True
        password = None
        if not isinstance(result, dict) or result.get('authenticated') is not True:
            raise RuntimeError('Login failed')
        cookies = [v.lower() for v in headers.get_all('Set-Cookie', []) if v.lower().startswith('airsense_session=')]
        if not any(all(flag in v for flag in ('; secure', '; httponly', 'samesite=strict')) for v in cookies):
            raise RuntimeError('Required cookie flags missing')
        status, _ = check('/api/auth/status', 200)
        if status.get('authenticated') is not True:
            raise RuntimeError('Session not recognized')
        model, _ = check('/api/temporal/model', 200)
        if not isinstance(model, dict):
            raise RuntimeError('Unexpected temporal model response')
    finally:
        password = None
        if logged_in:
            check('/api/auth/logout', 200, 'POST')
    check('/api/temporal/model', 401)
    print('Cloud authentication and read-only model metadata checks passed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('origin')
    args = parser.parse_args()
    try:
        run(args.origin)
    except Exception as exc:
        # Do not print raw transport exceptions, cookies or credentials.
        if isinstance(exc, (RuntimeError, ValueError)):
            print(str(exc), file=sys.stderr)
        else:
            print('Smoke test failed:', type(exc).__name__, file=sys.stderr)
        sys.exit(1)
