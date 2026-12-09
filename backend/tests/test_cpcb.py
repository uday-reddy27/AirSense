import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
import httpx
from sqlalchemy import create_engine, select, func
from sqlalchemy.pool import StaticPool
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app import cpcb, cpcb_store, cpcb_api
from app.security import public_request

NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)


def raw(**changes):
    return dict(country='India', state='Telangana', city='Hyderabad', station='Example station',
                last_update='08-12-2026 17:00:00', pollutant_id='PM2.5', pollutant_avg='42',
                pollutant_min='40', pollutant_max='45', pollutant_unit='NA', **{}) | changes


def client_for(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


class NormalizationTests(unittest.TestCase):
    def test_ist_and_unverified_unit(self):
        row = cpcb.normalize(raw(), 'Hyderabad', NOW)
        self.assertEqual(row['observed_at'], '2026-12-08T11:30:00+00:00')
        self.assertEqual(row['quality'], 'unit-unverified')
        self.assertIsNone(row['unit'])
        self.assertIsNone(row['averaging_period'])
        self.assertIsNone(row['latitude'])

    def test_explicit_units_and_coordinates(self):
        row = cpcb.normalize(raw(pollutant_id='OZONE', pollutant_unit='µg/m³', latitude='17.4', longitude='78.5'), 'Hyderabad', NOW)
        self.assertEqual((row['pollutant'], row['unit'], row['quality'], row['latitude']), ('O3','µg/m³','reported',17.4))

    def test_invalid_numbers_not_zero(self):
        for value in ['NA', 'NaN', 'inf', '-3', True, None]:
            with self.subTest(value=value):
                self.assertIsNone(cpcb.normalize(raw(pollutant_avg=value), 'Hyderabad', NOW)['average'])

    def test_inconsistent_range(self):
        self.assertEqual(cpcb.normalize(raw(pollutant_avg='200'), 'Hyderabad', NOW)['quality'], 'inconsistent-range')

    def test_wrong_city_and_future_rejected(self):
        for r in [raw(city='Delhi'), raw(last_update='09-12-2026 17:00:00'), raw(last_update='bad'), raw(country='USA')]:
            self.assertIsNone(cpcb.normalize(r, 'Hyderabad', NOW))

    def test_freshness_boundary(self):
        row = cpcb.normalize(raw(), 'Hyderabad', NOW)
        self.assertEqual(cpcb.freshness(row, NOW + timedelta(hours=5, minutes=30)), 'recent')
        self.assertEqual(cpcb.freshness(row, NOW + timedelta(hours=5, minutes=31)), 'stale')


class PaginationTests(unittest.TestCase):
    def test_multiple_pages(self):
        offsets = []
        def handler(request):
            offset = int(request.url.params['offset']); offsets.append(offset)
            self.assertEqual(request.url.params['filters[city]'], 'Hyderabad')
            return httpx.Response(200, json={'status':'ok','total':2,'records':[raw(station=f'Station {offset}')]})
        with client_for(handler) as client:
            result = cpcb.fetch_city(client, 'mock-key', 'Hyderabad', NOW)
        self.assertEqual(offsets, [0,1]); self.assertEqual(len(result['records']),2)

    def test_duplicate_conflict(self):
        with client_for(lambda _: httpx.Response(200,json={'status':'ok','total':2,'records':[raw(),raw(pollutant_avg='43')]})) as client:
            with self.assertRaises(cpcb.ProviderError):
                cpcb.fetch_city(client,'mock-key','Hyderabad',NOW)

    def test_repeated_page_rejected(self):
        with client_for(lambda _: httpx.Response(200,json={'status':'ok','total':2,'records':[raw()]})) as client:
            with self.assertRaises(cpcb.ProviderError):
                cpcb.fetch_city(client,'mock-key','Hyderabad',NOW)

    def test_partial_page_fails(self):
        def handler(request):
            return httpx.Response(200,json={'status':'ok','total':2,'records':[raw()] if request.url.params['offset']=='0' else []})
        with client_for(handler) as client:
            with self.assertRaises(cpcb.ProviderError):
                cpcb.fetch_city(client,'mock-key','Hyderabad',NOW)

    def test_http_error_does_not_leak_secret(self):
        with client_for(lambda _: httpx.Response(429)) as client:
            with self.assertRaises(cpcb.ProviderError) as e:
                cpcb.fetch_city(client,'mock-key','Hyderabad',NOW)
        self.assertNotIn('mock-key',str(e.exception))

    def test_invalid_snapshot_rejected(self):
        with client_for(lambda _: httpx.Response(200,json={'status':'ok','total':1,'records':[raw(city='Delhi')]})) as client:
            with self.assertRaises(cpcb.ProviderError):
                cpcb.fetch_city(client,'mock-key','Hyderabad',NOW)


class StoreAndApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread':False})
        self.row = cpcb.normalize(raw(), 'Hyderabad', NOW)
        self.snapshot = dict(city='Hyderabad', source=cpcb.SOURCE_URL, fetched_at=NOW.isoformat(), received=1, rejected=0, records=[self.row])
        self.app = FastAPI(); self.app.include_router(cpcb_api.router)
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close(); self.engine.dispose()

    def test_migration_opt_in(self):
        with patch.object(cpcb_api,'engine',return_value=self.engine):
            self.assertEqual(self.client.get('/api/cpcb/latest').json()['status'],'not-configured')
            cpcb_store.metadata.create_all(self.engine)
            self.assertEqual(self.client.get('/api/cpcb/latest').json()['status'],'no-snapshot')

    def test_history_idempotent_and_latest(self):
        cpcb_store.metadata.create_all(self.engine)
        cpcb_store.save_snapshot(self.engine,self.snapshot,NOW)
        cpcb_store.save_snapshot(self.engine,self.snapshot,NOW)
        with self.engine.connect() as c:
            self.assertEqual(c.execute(select(func.count()).select_from(cpcb_store.readings)).scalar_one(),1)
        self.assertEqual(cpcb_store.latest(self.engine,'Hyderabad',NOW)['records'][0]['freshness'],'recent')
        self.assertEqual(len(cpcb_store.history(self.engine,'Hyderabad',self.row['station_id'],'PM2.5',100,NOW)),1)

    def test_retention(self):
        cpcb_store.metadata.create_all(self.engine)
        cpcb_store.save_snapshot(self.engine,self.snapshot,NOW)
        later = NOW + timedelta(hours=73)
        cpcb_store.save_snapshot(self.engine,{**self.snapshot,'fetched_at':later.isoformat()},later)
        with self.engine.connect() as c:
            self.assertEqual(c.execute(select(func.count()).select_from(cpcb_store.readings)).scalar_one(),0)
        self.assertEqual(cpcb_store.latest(self.engine,'Hyderabad',later)['records'][0]['freshness'],'stale')

    def test_api_and_allowlist(self):
        cpcb_store.metadata.create_all(self.engine)
        cpcb_store.save_snapshot(self.engine,self.snapshot,NOW)
        with patch.object(cpcb_api,'engine',return_value=self.engine):
            data = self.client.get('/api/cpcb/latest').json()
            self.assertEqual(data['status'],'available')
            self.assertNotIn('aqi',data)
            self.assertEqual(self.client.get('/api/cpcb/latest?city=Unknown').status_code,422)
            self.assertEqual(self.client.get('/api/cpcb/history?city=Hyderabad&station_id=abc&pollutant=PM2.5').status_code,422)
            self.assertEqual(self.client.post('/api/cpcb/latest').status_code,405)
        for path in ('/api/cpcb/cities','/api/cpcb/latest','/api/cpcb/history'):
            self.assertTrue(public_request(path,'GET')); self.assertFalse(public_request(path,'POST'))
        self.assertFalse(public_request('/api/cpcb/collect','POST'))


if __name__ == '__main__': unittest.main()
