"""Bounded live-provider cache and rolling request budget (AirSense V2.2)."""
import asyncio
import hashlib
import json
import os
import threading
import time
from collections import Counter
from copy import deepcopy
from functools import lru_cache
from email.utils import parsedate_to_datetime

import httpx
from fastapi import HTTPException
from sqlalchemy import text

BASE = 'https://api.openweathermap.org'
SLOTS = 2048


def setting(name, default, low, high):
    value = int(os.getenv(name, str(default)))
    if not low <= value <= high:
        raise RuntimeError(f'Invalid {name}: expected {low}–{high}')
    return value


def cache_key(kind, value):
    return hashlib.sha256(f'{kind}:v1:{value}'.encode()).hexdigest()


def slot(key):
    return int(key[:8], 16) % SLOTS


class MemoryStore:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        self.entries = {}
        self.events = []
        self.blocked_until = 0
        self.day = -1
        self.day_count = 0

    def get(self, key):
        with self.lock:
            row = self.entries.get(slot(key))
            if row and row[0] == key:
                return deepcopy(row[1]), max(0, self.clock() - row[2])
            return None

    def put(self, key, value):
        with self.lock:
            self.entries[slot(key)] = (key, deepcopy(value), self.clock())

    def reserve(self, limit, daily=900):
        with self.lock:
            now = self.clock()
            self.events = [t for t in self.events if t > now - 60]
            day = int(now // 86400)
            if day != self.day:
                self.day, self.day_count = day, 0
            if now < self.blocked_until or len(self.events) >= limit or self.day_count >= daily:
                return False
            self.events.append(now)
            self.day_count += 1
            return True

    def cooldown(self, seconds):
        with self.lock:
            self.blocked_until = max(self.blocked_until, self.clock() + seconds)


class PostgreSQLStore:
    """Fixed cache slots and one serialized quota row; no DDL at runtime."""
    def __init__(self, engine):
        self.engine = engine

    def health(self):
        with self.engine.connect() as conn:
            conn.execute(text('SELECT slot,cache_key,payload,fetched_at FROM public.provider_cache LIMIT 0'))
            conn.execute(text('SELECT events,blocked_until,utc_day,day_count FROM public.provider_budget WHERE id=1')).one()
            for table, permissions in [('provider_cache', ('SELECT', 'INSERT', 'UPDATE')),
                                       ('provider_budget', ('SELECT', 'UPDATE'))]:
                for privilege in permissions:
                    if not conn.execute(text('SELECT has_table_privilege(current_user,:table,:privilege)'),
                                        {'table': 'public.' + table, 'privilege': privilege}).scalar_one():
                        raise RuntimeError('Provider cache database permissions missing')

    def get(self, key):
        with self.engine.connect() as conn:
            row = conn.execute(text('''SELECT payload,
                GREATEST(0, EXTRACT(EPOCH FROM clock_timestamp()-fetched_at)) AS age
                FROM public.provider_cache WHERE slot=:slot AND cache_key=:key'''),
                {'slot': slot(key), 'key': key}).one_or_none()
            return (row.payload, float(row.age)) if row else None

    def put(self, key, value):
        with self.engine.begin() as conn:
            conn.execute(text('''INSERT INTO public.provider_cache(slot,cache_key,payload,fetched_at)
                VALUES (:slot,:key,CAST(:payload AS jsonb),clock_timestamp())
                ON CONFLICT(slot) DO UPDATE SET cache_key=EXCLUDED.cache_key,
                payload=EXCLUDED.payload,fetched_at=EXCLUDED.fetched_at'''),
                {'slot': slot(key), 'key': key, 'payload': json.dumps(value, allow_nan=False)})

    def reserve(self, limit, daily=900):
        with self.engine.begin() as conn:
            row = conn.execute(text('''SELECT events, blocked_until, utc_day, day_count FROM public.provider_budget
                WHERE id=1 FOR UPDATE''')).one()
            now = float(conn.execute(text('SELECT EXTRACT(EPOCH FROM clock_timestamp())')).scalar_one())
            events = [float(t) for t in row.events if float(t) > now-60]
            day = int(now // 86400)
            day_count = row.day_count if row.utc_day == day else 0
            allowed = now >= row.blocked_until and len(events) < limit and day_count < daily
            if allowed:
                events.append(now)
                day_count += 1
            conn.execute(text('UPDATE public.provider_budget SET events=CAST(:events AS jsonb), utc_day=:day, day_count=:count WHERE id=1'),
                         {'events': json.dumps(events), 'day': day, 'count': day_count})
            return allowed

    def cooldown(self, seconds):
        with self.engine.begin() as conn:
            conn.execute(text('''UPDATE public.provider_budget SET blocked_until=GREATEST(blocked_until,
                EXTRACT(EPOCH FROM clock_timestamp())+:seconds) WHERE id=1'''), {'seconds': seconds})


class ProviderFailure(HTTPException):
    def __init__(self, status_code, detail, transient=False):
        super().__init__(status_code, detail)
        self.transient = transient


class ProviderCache:
    def __init__(self, store, ttl=300, stale=1800, geo_ttl=86400, limit=30, daily=900):
        self.store = store
        self.ttl, self.stale, self.geo_ttl, self.limit = ttl, stale, geo_ttl, limit
        self.metrics = Counter()
        self.guard = threading.Lock()
        self.local = threading.local()
        self.daily = daily

    def count(self, key):
        with self.guard:
            self.metrics[key] += 1

    def health(self):
        if isinstance(self.store, PostgreSQLStore):
            self.storage('health')

    def stats(self):
        with self.guard:
            return {'store': type(self.store).__name__, 'scope': 'process-local counters',
                    'observation_ttl_seconds': self.ttl, 'stale_max_age_seconds': self.stale,
                    'geocoding_ttl_seconds': self.geo_ttl, 'provider_requests_per_minute': self.limit,
                    'provider_requests_per_utc_day': self.daily,
                    'observation_rpm_ceiling': self.limit - min(12, self.limit // 2),
                    'observation_daily_ceiling': self.daily - min(300, self.daily // 2),
                    'counters': dict(self.metrics)}

    def lock_for(self, key):
        loop = asyncio.get_running_loop()
        if getattr(self.local, 'loop', None) is not loop:
            self.local.loop = loop
            self.local.locks = [asyncio.Lock() for _ in range(64)]
        return self.local.locks[slot(key) % len(self.local.locks)]

    def storage(self, method, *args):
        try:
            return getattr(self.store, method)(*args)
        except Exception:
            self.count('storage_errors')
            raise ProviderFailure(503, 'Provider cache storage unavailable', True) from None

    def reserve(self, observation=False):
        # Keep capacity available for the trusted forecasting worker.
        limit = self.limit - min(12, self.limit // 2) if observation else self.limit
        daily = self.daily - min(300, self.daily // 2) if observation else self.daily
        if not self.storage('reserve', limit, daily):
            self.count('budget_denied')
            raise ProviderFailure(503, 'OpenWeather request budget exhausted; retry shortly', True)
        self.count('provider_attempts')

    def response(self, response):
        status = response.status_code
        if status == 429:
            try:
                raw = response.headers.get('Retry-After', '60')
                try:
                    delay = int(raw)
                except ValueError:
                    delay = int(parsedate_to_datetime(raw).timestamp() - time.time())
                delay = max(60, delay)
            except (ValueError, TypeError, OverflowError, OSError):
                delay = 60
            self.storage('cooldown', delay)
            self.count('provider_429')
            raise ProviderFailure(503, 'OpenWeather quota temporarily unavailable', True)
        if status in (401, 403):
            raise ProviderFailure(503, 'OpenWeather access unavailable; check configuration')
        if status >= 500 or status == 408:
            raise ProviderFailure(502, 'OpenWeather temporarily unavailable', True)
        if status != 200:
            raise ProviderFailure(502, 'OpenWeather request failed')
        try:
            return response.json()
        except ValueError:
            raise ProviderFailure(502, 'Invalid OpenWeather response', True) from None

    async def fetch_async(self, client, path, params):
        for attempt in range(2):
            await asyncio.to_thread(self.reserve, True)
            try:
                response = await client.get(BASE + path, params=params)
            except httpx.RequestError:
                failure = ProviderFailure(502, 'OpenWeather network unavailable', True)
            else:
                # Process cooldown/storage operations off the event loop.
                try:
                    return await asyncio.to_thread(self.response, response)
                except ProviderFailure as exc:
                    failure = exc
            if attempt or failure.status_code != 502 or not failure.transient:
                raise failure
            self.count('retries')
            await asyncio.sleep(.25)

    def fetch_sync(self, client, path, params):
        for attempt in range(2):
            self.reserve()
            try:
                response = client.get(BASE + path, params=params)
            except httpx.RequestError:
                failure = ProviderFailure(502, 'OpenWeather network unavailable', True)
            else:
                try:
                    return self.response(response)
                except ProviderFailure as exc:
                    failure = exc
            if attempt or failure.status_code != 502 or not failure.transient:
                raise failure
            self.count('retries')
            time.sleep(.25)

    async def observation(self, key, loader):
        async with self.lock_for(key):
            cached = await asyncio.to_thread(self.storage, 'get', key)
            if cached and cached[1] <= self.ttl:
                self.count('observation_hits')
                return self.annotate(cached[0], 'fresh-cache', cached[1])
            self.count('observation_misses')
            try:
                value = await loader()
            except ProviderFailure as exc:
                if cached and exc.transient:
                    # Re-read age after network wait, never extend expiry on failure.
                    current = await asyncio.to_thread(self.storage, 'get', key)
                    if current and current[1] <= self.stale:
                        self.count('stale_served')
                        return self.annotate(current[0], 'stale-cache', current[1])
                raise
            await asyncio.to_thread(self.storage, 'put', key, value)
            return self.annotate(value, 'provider', 0)

    @staticmethod
    def annotate(value, state, age):
        return {**value, 'cache_status': state, 'cache_age_seconds': int(age)}

    async def geocode(self, key, loader):
        # Observation lock already coalesces identical city requests. No nested stripe lock.
        cached = await asyncio.to_thread(self.storage, 'get', key)
        if cached and cached[1] <= self.geo_ttl:
            self.count('geocoding_hits')
            return cached[0]
        value = await loader()
        await asyncio.to_thread(self.storage, 'put', key, value)
        return value


@lru_cache(maxsize=1)
def provider_cache():
    mode = os.getenv('AIRSENSE_PROVIDER_CACHE', 'memory').strip().lower()
    if mode == 'memory':
        store = MemoryStore()
    elif mode == 'postgres':
        from .database import engine
        if engine.dialect.name != 'postgresql':
            raise RuntimeError('PostgreSQL provider cache requires PostgreSQL')
        store = PostgreSQLStore(engine)
    else:
        raise RuntimeError('AIRSENSE_PROVIDER_CACHE must be memory or postgres')
    ttl = setting('AIRSENSE_OBSERVATION_TTL', 300, 30, 3600)
    stale = setting('AIRSENSE_OBSERVATION_STALE_MAX', 1800, ttl, 7200)
    geo = setting('AIRSENSE_GEOCODING_TTL', 86400, 300, 604800)
    limit = setting('AIRSENSE_PROVIDER_RPM', 30, 3, 120)
    daily = setting('AIRSENSE_PROVIDER_DAILY', 900, 30, 100000)
    return ProviderCache(store, ttl, stale, geo, limit, daily)


def runtime_fetch(client, url, params, provider):
    """Budget only runtime OpenWeather traffic; keep Open-Meteo behavior unchanged."""
    if url.startswith(BASE + '/'):
        return provider_cache().fetch_sync(client, url[len(BASE):], params)
    from .historical import fetch
    return fetch(client, url, params, provider)
