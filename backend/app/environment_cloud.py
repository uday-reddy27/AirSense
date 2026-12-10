"""Bounded, shared cloud cache and provider admission control. No runtime DDL.

Database clock and row locks serialize admissions; network calls run outside transactions.
Leases recover after worker death; fencing prevents expired workers overwriting cache.
The caps count cache-miss attempts, not vendor-specific billing units.
"""
import hashlib
import json
import os
from datetime import datetime, timezone
from contextvars import ContextVar
from functools import wraps
from time import monotonic
import httpx
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import text

POLICIES = {'cams': (12, 300, 9000), 'openaq': (12, 200, 6000), 'satellite': (6, 20, 120), 'firms': (8, 14, 240)}
LEASE_SECONDS = 180
DEADLINE = ContextVar("environment_deadline", default=None)
MAX_BYTES = 240_000  # margin below PostgreSQL's serialized JSON size limit


def enabled():
    return os.getenv('AIRSENSE_CLOUD_MODE', 'off').strip().lower() == 'on'


def satellite_enabled():
    return os.getenv('AIRSENSE_CLOUD_SATELLITE', 'off').strip().lower() == 'on'


def cloud_deadline(fn):
    """Bound cumulative network work on synchronous cloud endpoints, not local CLI."""
    @wraps(fn)
    def wrapped(*args, **kwargs):
        token = DEADLINE.set(monotonic()+17 if enabled() else None)
        try: return fn(*args, **kwargs)
        finally: DEADLINE.reset(token)
    return wrapped


def check_deadline():
    deadline = DEADLINE.get()
    if deadline is not None and monotonic()>=deadline:
        raise HTTPException(503,'Provider request time budget reached; retry later',headers={'Retry-After':'60'})


def provider_timeout(local_read,local_connect):
    check_deadline()
    deadline=DEADLINE.get()
    if deadline is None: return httpx.Timeout(local_read,connect=local_connect)
    remaining=deadline-monotonic()
    # Each network phase is independently bounded. This is not a hard platform timeout.
    return httpx.Timeout(max(.1,min(5,remaining/3)),connect=max(.1,min(3,remaining/4)))


def read_only(provider,queries,max_age):
    """Read prepared snapshots only, newest matching key first. No upstream calls."""
    try:
        db=store()
        for i,query in enumerate(queries):
            old=db.get(provider,key_for(query))
            if old and old[1]<=max_age:
                return old[0], 'cached' if i==0 else 'stale-cache', int(old[1])
    except Exception:
        raise HTTPException(503,'Shared environmental storage unavailable') from None
    raise HTTPException(503,'No prepared satellite observations for this area and product; select a prepared location or check later')


def key_for(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def slot_for(key, provider):
    return int(key[:8], 16) % (256 if provider=='satellite' else 64)


class Store:
    def __init__(self, engine):
        self.engine = engine

    def health(self, provider):
        with self.engine.connect() as conn:
            conn.execute(text('SELECT payload,cache_key,fetched_at FROM public.environment_provider_cache LIMIT 0'))
            conn.execute(text('SELECT provider,events,utc_day,utc_month,day_count,month_count,blocked_until,lease_id,lease_until FROM public.environment_provider_budget WHERE provider=:p'), {'p': provider}).one()
            for table, permissions in [('environment_provider_cache', ('SELECT','INSERT','UPDATE')), ('environment_provider_budget', ('SELECT','UPDATE'))]:
                for privilege in permissions:
                    if not conn.execute(text('SELECT has_table_privilege(current_user,:t,:v)'), {'t':'public.'+table,'v':privilege}).scalar_one():
                        raise RuntimeError('Missing environment provider permissions')

    def get(self, provider, key):
        with self.engine.connect() as conn:
            row = conn.execute(text('''SELECT payload,GREATEST(0,EXTRACT(EPOCH FROM clock_timestamp()-fetched_at)) AS age
                FROM public.environment_provider_cache WHERE provider=:p AND slot=:s AND cache_key=:k'''),
                {'p':provider,'s':slot_for(key,provider),'k':key}).one_or_none()
            return (row.payload, float(row.age)) if row else None

    def acquire(self, provider):
        rpm, daily, monthly = POLICIES[provider]
        with self.engine.begin() as conn:
            conn.execute(text("SET LOCAL lock_timeout = '3s'"))
            row = conn.execute(text('SELECT * FROM public.environment_provider_budget WHERE provider=:p FOR UPDATE'), {'p':provider}).one()
            now = float(conn.execute(text('SELECT EXTRACT(EPOCH FROM clock_timestamp())')).scalar_one())
            day = datetime.fromtimestamp(now,timezone.utc).date()
            month = day.replace(day=1)
            events = [float(v) for v in row.events if float(v)>now-60]
            dc = row.day_count if row.utc_day==day else 0
            mc = row.month_count if row.utc_month==month else 0
            if now<row.blocked_until or now<row.lease_until or len(events)>=rpm or dc>=daily or mc>=monthly:
                return None
            lease = str(uuid4())
            events.append(now)
            conn.execute(text('''UPDATE public.environment_provider_budget SET events=CAST(:e AS jsonb),utc_day=:d,utc_month=:m,
                day_count=:dc,month_count=:mc,lease_id=CAST(:l AS uuid),lease_until=:u WHERE provider=:p'''),
                {'e':json.dumps(events),'d':day,'m':month,'dc':dc+1,'mc':mc+1,'l':lease,'u':now+LEASE_SECONDS,'p':provider})
            return lease

    def put(self, provider, key, value, lease):
        # Don't persist oversized upstream payloads. They still count against the budget.
        encoded = json.dumps(value, allow_nan=False, ensure_ascii=True)
        if len(encoded.encode())>(30_000 if provider=='satellite' else MAX_BYTES):
            return False
        with self.engine.begin() as conn:
            conn.execute(text("SET LOCAL lock_timeout = '3s'"))
            owner = conn.execute(text('''SELECT lease_id FROM public.environment_provider_budget
                WHERE provider=:p AND lease_id=CAST(:l AS uuid) AND lease_until>EXTRACT(EPOCH FROM clock_timestamp()) FOR UPDATE'''),
                {'p':provider,'l':lease}).one_or_none()
            if not owner: return False
            conn.execute(text('''INSERT INTO public.environment_provider_cache(provider,slot,cache_key,payload,fetched_at)
                VALUES (:p,:s,:k,CAST(:v AS jsonb),clock_timestamp()) ON CONFLICT(provider,slot) DO UPDATE
                SET cache_key=EXCLUDED.cache_key,payload=EXCLUDED.payload,fetched_at=EXCLUDED.fetched_at'''),
                {'p':provider,'s':slot_for(key,provider),'k':key,'v':encoded})
            return True

    def release(self, provider, lease, cooldown=0):
        with self.engine.begin() as conn:
            conn.execute(text("SET LOCAL lock_timeout = '3s'"))
            conn.execute(text('''UPDATE public.environment_provider_budget SET lease_id=NULL,lease_until=0,
                blocked_until=CASE WHEN :c>0 THEN GREATEST(blocked_until,EXTRACT(EPOCH FROM clock_timestamp())+:c) ELSE blocked_until END
                WHERE provider=:p AND lease_id=CAST(:l AS uuid)'''), {'p':provider,'l':lease,'c':cooldown})


def store():
    from .database import engine
    if engine.dialect.name!='postgresql': raise RuntimeError('Shared environmental storage requires PostgreSQL')
    return Store(engine)


def storage_ready(provider):
    try:
        store().health(provider)
        return True
    except Exception:
        return False


def run(provider, query, loader, ttl, stale=0, *, cache_key=None):
    """Returns payload, cache status, age. Fail closed on DB errors; no memory fallback."""
    try:
        db = store()
        key = cache_key if cache_key is not None else key_for(query)
        old = db.get(provider,key)
        if old and old[1]<ttl: return old[0],'cached',int(old[1])
        lease = db.acquire(provider)
    except Exception:
        raise HTTPException(503,'Shared environmental storage unavailable; retry later',headers={'Retry-After':'60'}) from None
    if not lease:
        if old and stale and old[1]<=stale: return old[0],'stale-cache',int(old[1])
        raise HTTPException(503,'Environmental provider busy or shared budget reached',headers={'Retry-After':'60'})
    cooldown = 0
    try:
        # Race between read and lease acquisition: reuse an intervening fresh result.
        try:
            current = db.get(provider,key)
        except Exception:
            raise HTTPException(503,'Shared environmental storage unavailable') from None
        if current and current[1]<ttl: return current[0],'cached',int(current[1])
        try:
            check_deadline()
            result = loader()
        except HTTPException as exc:
            if exc.headers and exc.headers.get('Retry-After')=='300': cooldown=300
            if old and stale and old[1]<=stale and exc.status_code in (502,503): return old[0],'stale-cache',int(old[1])
            raise
        try:
            persisted = db.put(provider,key,result,lease)
        except Exception:
            raise HTTPException(503,'Shared environmental cache write failed') from None
        return result,('provider' if persisted else 'provider-uncached'),0
    finally:
        try: db.release(provider,lease,cooldown)
        except Exception: pass  # lease expires; no fallback or retry storm
