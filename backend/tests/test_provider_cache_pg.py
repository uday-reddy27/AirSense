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


@unittest.skipUnless(os.getenv('AIRSENSE_RUN_PG_CACHE_TESTS')=='1','PostgreSQL environmental cache integration is opt-in')
class EnvironmentPostgreSQLTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.container_runtime import configure_database
        from app.environment_cloud import Store
        with patch.dict(os.environ):
            configure_database()
            url=make_url(os.environ['DATABASE_URL']).set(database='airsense_cache_test')
        if url.host!='db' or url.database!='airsense_cache_test':
            raise RuntimeError('Only isolated Docker cache test database is allowed')
        cls.engines=[create_engine(url,hide_parameters=True) for _ in range(2)]
        for engine in cls.engines: cls.addClassCleanup(engine.dispose)
        with cls.engines[0].connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
            if conn.execute(text('SELECT current_database()')).scalar_one()!='airsense_cache_test': raise RuntimeError('Unexpected test database')
            with conn.connection.driver_connection.cursor() as cur:
                cur.execute((Path(__file__).resolve().parents[1]/'app/sql/005_environment_cloud.sql').read_text())
                cur.execute((Path(__file__).resolve().parents[1]/'app/sql/006_firms_provider.sql').read_text())
        cls.stores=[Store(engine) for engine in cls.engines]
        for store in cls.stores:
            for p in ('cams','openaq','satellite','firms'): store.health(p)

    def setUp(self):
        with self.engines[0].begin() as conn:
            conn.execute(text('DELETE FROM public.environment_provider_cache'))
            conn.execute(text("UPDATE public.environment_provider_budget SET events='[]',utc_day=NULL,utc_month=NULL,day_count=0,month_count=0,blocked_until=0,lease_id=NULL,lease_until=0"))

    def test_replica_cache_and_lease(self):
        from app.environment_cloud import key_for
        a,b=self.stores;k=key_for(['air',17.4,78.5]);lease=a.acquire('cams');self.assertIsNotNone(lease)
        self.assertIsNone(b.acquire('cams'));self.assertTrue(a.put('cams',k,{'value':176},lease));a.release('cams',lease)
        self.assertEqual(b.get('cams',k)[0],{'value':176});self.assertIsNone(b.get('openaq',k));self.assertIsNotNone(b.acquire('cams'))

    def test_atomic_lease_across_engines(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda i:self.stores[i%2].acquire('cams'),range(16)))
        self.assertEqual(sum(v is not None for v in results),1)

    def test_expired_lease_fencing(self):
        from app.environment_cloud import key_for
        a,b=self.stores;old=a.acquire('cams')
        with self.engines[0].begin() as conn: conn.execute(text("UPDATE public.environment_provider_budget SET lease_until=0 WHERE provider='cams'"))
        new=b.acquire('cams');self.assertIsNotNone(new);self.assertNotEqual(old,new)
        self.assertFalse(a.put('cams',key_for('x'),{'bad':1},old));a.release('cams',old);self.assertIsNone(a.acquire('cams'));b.release('cams',new)

    def test_provider_isolation_and_cooldown(self):
        a,b=self.stores;lease=a.acquire('openaq');a.release('openaq',lease,300)
        self.assertIsNone(b.acquire('openaq'));self.assertIsNotNone(b.acquire('cams'));self.assertIsNotNone(b.acquire('satellite'))

    def test_shared_daily_monthly_cap(self):
        from app.environment_cloud import POLICIES
        a,b=self.stores
        with patch.dict(POLICIES,{'satellite':(2,1,1)}):
            lease=a.acquire('satellite');a.release('satellite',lease);self.assertIsNone(b.acquire('satellite'))
            with self.engines[0].begin() as conn: conn.execute(text("UPDATE public.environment_provider_budget SET events='[]',utc_day=utc_day-1 WHERE provider='satellite'"))
            self.assertIsNone(b.acquire('satellite'))
            with self.engines[0].begin() as conn: conn.execute(text("UPDATE public.environment_provider_budget SET utc_month=utc_month-32 WHERE provider='satellite'"))
            self.assertIsNotNone(b.acquire('satellite'))

    def test_migration_preserves_existing_budget(self):
        a,b=self.stores;lease=a.acquire('satellite');a.release('satellite',lease)
        with self.engines[0].connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
            with conn.connection.driver_connection.cursor() as cur: cur.execute((Path(__file__).resolve().parents[1]/'app/sql/005_environment_cloud.sql').read_text())
        with self.engines[1].connect() as conn:
            self.assertEqual(conn.execute(text("SELECT day_count FROM public.environment_provider_budget WHERE provider='satellite'")).scalar_one(),1)

    def test_firms_migration_and_cross_instance_cache(self):
        from app.environment_cloud import key_for
        a,b=self.stores
        lease=a.acquire('firms'); self.assertIsNotNone(lease)
        self.assertIsNotNone(b.acquire('cams'))
        k=key_for(['firms-v1','Hyderabad']); self.assertTrue(a.put('firms',k,{'count':0},lease)); a.release('firms',lease)
        with self.engines[0].connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
            with conn.connection.driver_connection.cursor() as cur:
                cur.execute((Path(__file__).resolve().parents[1]/'app/sql/006_firms_provider.sql').read_text())
        self.assertEqual(b.get('firms',k)[0],{'count':0})
        with self.engines[1].connect() as conn:
            self.assertEqual(conn.execute(text("SELECT day_count FROM public.environment_provider_budget WHERE provider='firms'")).scalar_one(),1)
