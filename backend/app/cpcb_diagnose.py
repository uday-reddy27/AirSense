"""Single-request OGD diagnostic; never prints request URLs, keys or raw bodies."""
import argparse
import getpass
import json
import logging
import os
import time

import httpx

from .cpcb import API_URL, CITIES, network_message


def diagnose(client, key, city='Hyderabad', limit=1, unfiltered=False, emit=print):
    params = {'api-key': key, 'format': 'json', 'limit': limit, 'offset': 0}
    if not unfiltered:
        params['filters[city]'] = city
    started = time.monotonic()
    emit(f'OGD diagnostic: {"unfiltered" if unfiltered else city}, limit={limit}')
    try:
        with client.stream('GET', API_URL, params=params) as response:
            emit(f'HTTP {response.status_code} (headers after {time.monotonic()-started:.1f}s)')
            if response.status_code != 200:
                emit('Non-success HTTP response; no response body displayed.')
                return 1
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 2_000_000:
                    emit('Response exceeded diagnostic size limit.')
                    return 1
        emit(f'Body received: {len(body)} bytes; elapsed {time.monotonic()-started:.1f}s')
        try:
            data = json.loads(body)
        except (ValueError, UnicodeError):
            emit('Response is not valid JSON.')
            return 1
        if not isinstance(data, dict):
            emit('Unexpected JSON root.')
            return 1
        ok = data.get('status') == 'ok'
        emit(f'API status ok: {ok}')
        records = data.get('records')
        if not isinstance(records, list):
            emit('Missing or invalid records list.')
            return 1
        emit(f'Records returned: {len(records)}')
        if not ok or not records:
            emit('No successful nonempty data response.')
            return 1
        emit('Diagnostic successful. No records written to database.')
        return 0
    except httpx.HTTPError as exc:
        emit(f'{network_message(exc)} (elapsed {time.monotonic()-started:.1f}s)')
        return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--city', choices=CITIES, default='Hyderabad')
    parser.add_argument('--unfiltered', action='store_true')
    parser.add_argument('--limit', type=int, choices=(1, 100), default=1)
    parser.add_argument('--read-timeout', type=int, choices=(45, 90, 120), default=45)
    args = parser.parse_args()
    for name in ('httpx', 'httpcore'):
        logging.getLogger(name).setLevel(logging.WARNING)
    key = (os.getenv('CPCB_API_KEY') or getpass.getpass('data.gov.in API key: ')).strip()
    if not key:
        parser.error('A government API key is required.')
    with httpx.Client(timeout=httpx.Timeout(args.read_timeout, connect=15), follow_redirects=False) as client:
        return diagnose(client, key, args.city, args.limit, args.unfiltered)


if __name__ == '__main__':
    raise SystemExit(main())
