"""Opt-in integration: isolated CI database only; never touches Neon."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from app.provider_cache import PostgreSQLStore, cache_key


@unittest.skipUnless(os.getenv('AIRSENSE_RUN_PG_CACHE_TESTS')=='1','PostgreSQL cache integration is opt-in')
class PostgreSQLCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.container_runtime import configure_database
        with patch.dict(os.environ):
            configure_database()
            url=make_url(os.environ['DATABASE_URL']).set(database='airsense_cache_test')
        if url.host!='db' or url.database!='airsense_cache_test':
            raise RuntimeError('Only isolated Docker cache test database is allowed')
        cls.engines=[create_engine(url, hide_parameters=True) for _ in range(2)]
        for engine in cls.engines: cls.addClassCleanup(engine.dispose)
        with cls.engines[0].connect() as conn:
            if conn.execute(text('SELECT current_database()')).scalar_one()!='airsense_cache_test':
                raise RuntimeError('Unexpected test database')
        with cls.engines[0].connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
            with connection.connection.driver_connection.cursor() as cur:
                cur.execute((Path(__file__).resolve().parents[1]/'app/sql/003_provider_cache.sql').read_text())
        cls.stores=[PostgreSQLStore(engine) for engine in cls.engines]
        for store in cls.stores: store.health()

    def setUp(self):
        with self.engines[0].begin() as conn:
            conn.execute(text('DELETE FROM public.provider_cache'))
            conn.execute(text("UPDATE public.provider_budget SET events='[]', blocked_until=0, utc_day=-1, day_count=0 WHERE id=1"))

    def test_persistent_payload(self):
        key=cache_key('test','Hyderabad')
        self.stores[0].put(key,{'value':123})
        self.assertEqual(self.stores[1].get(key)[0],{'value':123})
        self.assertGreaterEqual(self.stores[1].get(key)[1],0)

    def test_atomic_budget_across_engines(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda i:self.stores[i%2].reserve(10,900),range(24)))
        self.assertEqual(sum(results),10)

    def test_shared_cooldown_and_daily_cap(self):
        self.assertTrue(self.stores[0].reserve(30,1))
        self.assertFalse(self.stores[1].reserve(30,1))
        self.stores[0].cooldown(90)
        self.assertFalse(self.stores[1].reserve(30,900))
