"""No network, credentials, trained model, or database required."""
import asyncio
import unittest
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app import weather
from app.provider_cache import MemoryStore, ProviderCache, ProviderFailure, cache_key, slot, SLOTS


class Clock:
    def __init__(self):
        self.now = 1_700_000_000
    def __call__(self):
        return self.now


class CacheTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = Clock()
        self.store = MemoryStore(self.clock)
        self.cache = ProviderCache(self.store, ttl=300, stale=1800)
        self.calls = []
        self.failure = None
        self.key = patch.object(weather, 'KEY', 'test-only')
        self.config = patch.object(weather, 'provider_cache', return_value=self.cache)
        real = httpx.AsyncClient
        self.client = patch.object(weather.httpx, 'AsyncClient', side_effect=lambda **kw: real(transport=httpx.MockTransport(self.handler), **kw))
        for p in (self.key, self.config, self.client):
            p.start(); self.addCleanup(p.stop)

    def handler(self, req):
        path = req.url.path
        self.calls.append(path)
        if self.failure and not path.endswith('/direct'):
            if self.failure == 'invalid':
                return httpx.Response(200, json={})
            if self.failure == 'network':
                raise httpx.ConnectError('test', request=req)
            return httpx.Response(self.failure, headers={'Retry-After': '90'})
        if path.endswith('/direct'):
            if req.url.params['q'].casefold() == 'unknown':
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=[{'name':'Hyderabad','country':'IN','lat':17.3,'lon':78.4}])
        if path.endswith('/weather'):
            return httpx.Response(200, json={'main':{'temp':27,'humidity':55,'pressure':1011},'wind':{'speed':3},'weather':[{'description':'clear sky'}]})
        return httpx.Response(200, json={'list':[{'dt':1700000000,'main':{'aqi':3},'components':{'pm2_5':45,'pm10':80,'no2':22,'so2':5,'co':300,'o3':25}}]})

    async def test_cold_then_normalized_hit(self):
        a = await weather.live('Hyderabad, IN')
        b = await weather.live(' hyderabad ,in ')
        self.assertEqual(len(self.calls), 3)
        self.assertEqual((a['cache_status'], b['cache_status']), ('provider','fresh-cache'))
        self.assertEqual(a['observed_at'], b['observed_at'])
        self.assertEqual(b['measurements']['co'],300)

    async def test_same_city_concurrency(self):
        result = await asyncio.gather(*(weather.live('Hyderabad,IN') for _ in range(20)))
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(sum(r['cache_status']=='provider' for r in result), 1)

    async def test_ttl_refresh_reuses_geocoding(self):
        await weather.live('Hyderabad,IN')
        self.clock.now += 301
        result = await weather.live('Hyderabad,IN')
        self.assertEqual(result['cache_status'], 'provider')
        self.assertEqual(len(self.calls), 5)

    async def test_stale_on_outage_and_expiry(self):
        first = await weather.live('Hyderabad,IN')
        self.clock.now += 301
        self.failure = 503
        old = await weather.live('Hyderabad,IN')
        self.assertEqual(old['cache_status'], 'stale-cache')
        self.assertEqual(old['observed_at'], first['observed_at'])
        self.assertEqual(old['cache_age_seconds'], 301)
        self.clock.now += 1500
        with self.assertRaises(ProviderFailure):
            await weather.live('Hyderabad,IN')

    async def test_no_stale_on_auth_failure(self):
        await weather.live('Hyderabad,IN')
        self.clock.now += 301
        self.failure = 401
        with self.assertRaises(ProviderFailure) as ctx:
            await weather.live('Hyderabad,IN')
        self.assertEqual(ctx.exception.status_code,503)
        self.assertEqual(len(self.calls),4)

    async def test_429_cooldown_no_retry(self):
        await weather.live('Hyderabad,IN')
        self.clock.now += 301
        self.failure = 429
        self.assertEqual((await weather.live('Hyderabad,IN'))['cache_status'],'stale-cache')
        self.assertEqual(len(self.calls),4)
        self.assertEqual((await weather.live('Hyderabad,IN'))['cache_status'],'stale-cache')
        self.assertEqual(len(self.calls),4)
        self.clock.now += 91
        self.failure = None
        self.assertEqual((await weather.live('Hyderabad,IN'))['cache_status'],'provider')

    async def test_invalid_data_not_cached(self):
        self.failure = 'invalid'
        with self.assertRaises(ProviderFailure):
            await weather.live('Hyderabad,IN')
        self.assertIsNone(self.store.get(cache_key('observation','hyderabad,in')))
        self.failure = None
        self.assertEqual((await weather.live('Hyderabad,IN'))['cache_status'],'provider')

    async def test_unknown_city_not_cached(self):
        with self.assertRaises(HTTPException) as ctx:
            await weather.live('Unknown')
        self.assertEqual(ctx.exception.status_code,404)
        self.assertEqual(len(self.calls),1)
        self.assertIsNone(self.store.get(cache_key('observation','unknown')))

    async def test_budget_denial_no_provider_call(self):
        for _ in range(18): self.assertTrue(self.store.reserve(30))
        with self.assertRaises(ProviderFailure):
            await weather.live('Hyderabad,IN')
        self.assertEqual(self.calls,[])
        # Trusted worker still has twelve attempts available.
        for _ in range(12): self.cache.reserve()
        with self.assertRaises(ProviderFailure): self.cache.reserve()

    async def test_storage_failure_fails_closed(self):
        with patch.object(self.store,'get',side_effect=RuntimeError('secret')):
            with self.assertRaises(ProviderFailure) as ctx:
                await weather.live('Hyderabad,IN')
        self.assertNotIn('secret',str(ctx.exception.detail))
        self.assertEqual(self.calls,[])

    async def test_network_retry_is_bounded(self):
        self.failure = 'network'
        with self.assertRaises(ProviderFailure):
            await weather.live('Hyderabad,IN')
        self.assertEqual(len(self.calls),3)  # geo + two weather attempts
        self.assertEqual(self.cache.stats()['counters']['retries'],1)


class BudgetTests(unittest.TestCase):
    def test_daily_limit_and_utc_reset(self):
        clock=Clock(); store=MemoryStore(clock)
        for _ in range(3): self.assertTrue(store.reserve(30,3))
        clock.now += 61
        self.assertFalse(store.reserve(30,3))
        clock.now = (int(clock.now // 86400)+1)*86400
        self.assertTrue(store.reserve(30,3))

    def test_rolling_window(self):
        clock=Clock(); store=MemoryStore(clock)
        self.assertTrue(store.reserve(1)); self.assertFalse(store.reserve(1))
        clock.now += 60
        self.assertTrue(store.reserve(1))

    def test_bounded_slots_and_collision(self):
        store=MemoryStore(); seen={}
        for i in range(SLOTS+1):
            key=cache_key('test',str(i)); index=slot(key)
            store.put(key,{'value':i})
            if index in seen: self.assertIsNone(store.get(seen[index]))
            seen[index]=key
        self.assertLessEqual(len(store.entries), SLOTS)

    def test_sync_provider_budget_and_retry(self):
        store=MemoryStore(); cache=ProviderCache(store)
        calls=[]
        def handler(req):
            calls.append(req.url.path)
            return httpx.Response(500 if len(calls)==1 else 200,json={'ok':True})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            self.assertEqual(cache.fetch_sync(client,'/data/2.5/air_pollution/history',{}),{'ok':True})
        self.assertEqual(cache.stats()['counters']['provider_attempts'],2)


if __name__ == '__main__': unittest.main()
