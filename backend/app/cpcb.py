"""CPCB OGD collector. Raw reported averages are not official AQI or hourly samples."""
import hashlib
import json
import math
import ssl
import socket
from datetime import datetime, timedelta, timezone

import httpx

SOURCE_URL = 'https://data.gov.in/resource/real-time-air-quality-index-various-locations'
API_URL = 'https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69'
CITIES = ('Hyderabad', 'Delhi', 'Mumbai', 'Bengaluru', 'Chennai', 'Kolkata')
POLLUTANTS = {'PM2.5', 'PM10', 'NO2', 'SO2', 'CO', 'O3', 'NH3', 'PB'}
IST = timezone(timedelta(hours=5, minutes=30))
PAGE_SIZE = 100
MAX_RECORDS = 1500
MAX_PAGES = 20
FRESH_HOURS = 6
RETENTION_HOURS = 72


class ProviderError(RuntimeError):
    pass


def utcnow():
    return datetime.now(timezone.utc)


def number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


def concentration(value):
    value = number(value)
    return value if value is not None and value >= 0 else None


def clean(value):
    return ' '.join(value.split()) if isinstance(value, str) else ''


def source_time(value):
    try:
        # OGD's documented local timestamp is interpreted as IST. Explicit ISO offsets are retained.
        raw = clean(value)
        try:
            dt = datetime.strptime(raw, '%d-%m-%Y %H:%M:%S').replace(tzinfo=IST)
        except ValueError:
            dt = datetime.fromisoformat(raw.replace('Z', '+00:00'))
            if dt.tzinfo is None:
                return None
        return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def reported_value(row, legacy, current):
    # Prefer the documented legacy field if present. Conflicting numeric aliases
    # are not safe to use; never silently choose one of two different readings.
    if legacy in row and current in row:
        a, b = concentration(row[legacy]), concentration(row[current])
        if a != b:
            return None
        return a
    return concentration(row.get(legacy, row.get(current)))


def network_message(exc):
    # Do not stringify any exception or request; URLs contain the API key.
    chain, current = [], exc
    while current is not None and len(chain) < 8 and all(current is not x for x in chain):
        chain.append(current)
        current = current.__cause__ or current.__context__
    if any(isinstance(x, ssl.SSLError) for x in chain):
        return 'OGD TLS certificate or handshake failure; check certificate trust and system clock'
    if any(isinstance(x, socket.gaierror) for x in chain):
        return 'OGD DNS resolution failed; check network and DNS'
    if isinstance(exc, httpx.ConnectTimeout):
        return 'OGD connection timed out; check network or provider availability'
    if isinstance(exc, httpx.ReadTimeout):
        return 'OGD response timed out; provider may be slow or unavailable'
    if isinstance(exc, httpx.TimeoutException):
        return 'OGD request timed out'
    if isinstance(exc, httpx.ProxyError):
        return 'OGD proxy connection failed; check proxy configuration'
    if isinstance(exc, httpx.ConnectError):
        return 'OGD connection failed (DNS, TLS, network or firewall); check connectivity'
    if isinstance(exc, httpx.RemoteProtocolError):
        return 'OGD server disconnected or returned an invalid HTTP response'
    return 'OGD HTTP transport failed (' + type(exc).__name__ + ')'


def normalize(row, city, now):
    if not isinstance(row, dict):
        return None
    state, station = clean(row.get('state')), clean(row.get('station'))
    name = clean(row.get('city'))
    if (name.casefold() != city.casefold() or clean(row.get('country')).casefold() != 'india'
            or not state or not station or max(len(state), len(station)) > 250):
        return None
    pollutant = clean(row.get('pollutant_id')).upper()
    pollutant = {'OZONE': 'O3', 'PM25': 'PM2.5'}.get(pollutant, pollutant)
    observed = source_time(row.get('last_update'))
    if pollutant not in POLLUTANTS or observed is None or observed > now + timedelta(minutes=5):
        return None
    raw_unit = clean(row.get('pollutant_unit'))
    unit_key = raw_unit.lower().replace('μ', 'u').replace('µ', 'u').replace('³', '3').replace('^', '').replace(' ', '')
    unit = {'ug/m3': 'µg/m³', 'mg/m3': 'mg/m³'}.get(unit_key)
    avg = reported_value(row, 'pollutant_avg', 'avg_value')
    lo = reported_value(row, 'pollutant_min', 'min_value')
    hi = reported_value(row, 'pollutant_max', 'max_value')
    if (lo is not None and hi is not None and lo > hi) or (avg is not None and ((lo is not None and avg < lo) or (hi is not None and avg > hi))):
        quality = 'inconsistent-range'
    elif avg is None:
        quality = 'missing-average'
    elif unit is None:
        quality = 'unit-unverified'
    else:
        quality = 'reported'
    lat, lon = number(row.get('latitude')), number(row.get('longitude'))
    if lat is None or lon is None or not (6 <= lat <= 38 and 67 <= lon <= 98):
        lat = lon = None
    key = hashlib.sha256(json.dumps([state.casefold(), city.casefold(), station.casefold()], ensure_ascii=False).encode()).hexdigest()
    return dict(station_id=key, station=station, city=city, state=state,
                pollutant=pollutant, observed_at=observed.isoformat(), average=avg, minimum=lo, maximum=hi,
                unit=unit, reported_unit=raw_unit[:80] or None, quality=quality,
                latitude=lat, longitude=lon, averaging_period=None)


def fetch_city(client, api_key, city, now=None):
    """Bounded, complete pagination. Reject changing totals, duplicate conflicts and partial snapshots."""
    if city not in CITIES or not api_key:
        raise ProviderError('Invalid collector configuration')
    now = now or utcnow()
    offset, total, rows = 0, None, {}
    rejected = 0
    pages = 0
    seen_pages = set()
    while True:
        pages += 1
        if pages > MAX_PAGES:
            raise ProviderError('OGD page budget exceeded')
        try:
            with client.stream('GET', API_URL, params={'api-key': api_key, 'format': 'json', 'filters[city]': city, 'limit': PAGE_SIZE, 'offset': offset}) as response:
                if response.status_code != 200:
                    hints = {401: 'authentication rejected; verify API key', 403: 'access forbidden; verify API access',
                             429: 'rate limited; stop and verify quota', 404: 'resource not found; verify current resource ID'}
                    hint = hints.get(response.status_code, 'provider unavailable or gateway error' if response.status_code >= 500 else 'unexpected HTTP response')
                    raise ProviderError(f'OGD HTTP {response.status_code}: {hint}')
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 2_000_000:
                        raise ProviderError('OGD response exceeds size limit')
            try:
                data = json.loads(body)
            except (ValueError, UnicodeError):
                raise ProviderError('OGD HTTP 200 but body is not valid JSON; provider or network gateway may have returned HTML') from None
            if not isinstance(data, dict):
                raise ProviderError('OGD JSON root is not an object')
            if data.get('status') != 'ok':
                raise ProviderError('OGD HTTP 200 but API status is not ok; verify credentials and resource access')
            if not isinstance(data.get('records'), list):
                raise ProviderError('OGD JSON records field is missing or not a list')
            try:
                value = data['total']
                if isinstance(value, bool) or not (isinstance(value, int) or isinstance(value, str) and value.isdecimal()):
                    raise ValueError
                current_total = int(value)
            except (ValueError, KeyError, TypeError, OverflowError):
                raise ProviderError('OGD JSON total field is missing or invalid') from None
            records = data['records']
            if current_total == 0:
                raise ProviderError('OGD returned zero records for the city filter')
            if current_total < 0 or current_total > MAX_RECORDS:
                raise ProviderError('OGD total outside the configured record limit; verify city filtering')
            if total is not None and total != current_total:
                raise ProviderError('OGD total changed during pagination; retry the probe later')
            total = current_total
            digest = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()
            if digest in seen_pages:
                raise ProviderError('Repeated OGD page')
            seen_pages.add(digest)
            if not records or len(records) > PAGE_SIZE or offset + len(records) > total:
                raise ProviderError('Incomplete OGD pagination')
        except ProviderError:
            raise
        except httpx.HTTPError as exc:
            raise ProviderError(network_message(exc)) from None
        except (ValueError, KeyError, TypeError, OverflowError):
            raise ProviderError('OGD unexpected response data; schema validation failed') from None
        for raw in records:
            row = normalize(raw, city, now)
            if row is None:
                rejected += 1
                continue
            key = (row['station_id'], row['pollutant'])
            previous = rows.get(key)
            if previous and previous['observed_at'] == row['observed_at'] and previous != row:
                raise ProviderError('Conflicting OGD readings at the same station and time')
            if previous is None or row['observed_at'] > previous['observed_at']:
                rows[key] = row
        offset += len(records)
        if offset == total:
            break
    if not rows:
        raise ProviderError('No valid station records')
    return dict(city=city, fetched_at=now.isoformat(), source=SOURCE_URL, received=total, rejected=rejected,
                records=sorted(rows.values(), key=lambda r: (r['station'], r['pollutant'])))


def freshness(row, now=None):
    now = now or utcnow()
    dt = source_time(row.get('observed_at'))
    if dt is None or dt > now + timedelta(minutes=5):
        return 'unavailable'
    return 'stale' if now - dt > timedelta(hours=FRESH_HOURS) else 'recent'
