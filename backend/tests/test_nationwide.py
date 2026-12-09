import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch,Mock
import json, os
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app import national_aqi as aqi, nationwide_api as api
from app.security import install_security

FIXTURE=Path(__file__).parent/'fixtures'/'cams_hyderabad_20261209.json'
class AQITests(unittest.TestCase):
    def setUp(self):
        self.payload=json.loads(FIXTURE.read_text());self.rows=aqi.parse_hourly(self.payload)
        self.at=datetime(2026,12,9,9,30,tzinfo=timezone.utc)
    def test_breakpoints(self):
        for k,breaks in aqi.BREAKS.items():
            for i,v in enumerate(breaks): self.assertEqual(aqi.index(k,v),(aqi.BANDS[i+1],)*2)
    def test_interpolation(self): self.assertEqual(aqi.index('pm2_5',45),(75,75))
    def test_open_ended(self):
        self.assertEqual(aqi.index('pm2_5',251),(401,500));self.assertEqual(aqi.index('ozone',209),(301,500))
    def test_actual_fixture(self):
        r=aqi.estimate(self.rows,self.at);self.assertEqual(len(r['pollutants']),6);self.assertEqual(r['dominant'],['ozone']);self.assertEqual(r['category'],'Moderate')
        self.assertEqual(r['aqi'],170)
    def test_co_units(self):
        r=aqi.estimate(self.rows,self.at);p=next(p for p in r['pollutants'] if p['pollutant']=='carbon_monoxide');self.assertLess(p['lower'],50);self.assertEqual(p['samples'],8)
    def test_no_future_leakage(self):
        r=aqi.estimate(self.rows,self.at);self.rows[self.at+timedelta(hours=1)]={k:999999 for k in aqi.KEYS};self.assertEqual(aqi.estimate(self.rows,self.at),r)
    def test_missing_units(self):
        self.payload['hourly_units']['pm2_5']='NA';r=aqi.estimate(aqi.parse_hourly(self.payload),self.at);self.assertNotIn('pm2_5',[p['pollutant'] for p in r['pollutants']])
    def test_bad_time(self):
        self.payload['hourly']['time'][1]=self.payload['hourly']['time'][0]
        with self.assertRaises(ValueError): aqi.parse_hourly(self.payload)
    def test_missing_pm(self):
        for row in self.rows.values(): row.pop('pm2_5',None);row.pop('pm10',None)
        self.assertIsNone(aqi.estimate(self.rows,self.at)['range'])
    def test_missing_8h(self):
        self.rows[self.at-timedelta(hours=2)].pop('ozone');r=aqi.estimate(self.rows,self.at);self.assertNotIn('ozone',[p['pollutant'] for p in r['pollutants']])
    def test_no_current_sample(self):
        self.rows[self.at].pop('pm10');self.assertNotIn('pm10',[p['pollutant'] for p in aqi.estimate(self.rows,self.at)['pollutants']])
    def test_high_ozone_range(self):
        for i in range(8):self.rows[self.at-timedelta(hours=i)]['ozone']=250
        r=aqi.estimate(self.rows,self.at);self.assertIsNone(r['aqi']);self.assertEqual(r['range'],[301,500])
    def test_unknown_invalid(self):
        for v in [-1,float('nan'),float('inf'),True,'20']:
            with self.assertRaises(ValueError):aqi.index('pm2_5',v)

class APITests(unittest.TestCase):
    def setUp(self):
        api.CACHE.clear();api.EVENTS.clear();api.DAY=-1;api.COUNT=0;api.BLOCK=0
        env=patch.dict(os.environ,{'AIRSENSE_PUBLIC_ACCESS':'on','AIRSENSE_CLOUD_MODE':'off'});env.start();self.addCleanup(env.stop)
        app=FastAPI();app.include_router(api.router);store=Mock();store.allow_request.return_value=True;store.is_valid.return_value=False
        install_security(app,enabled=True,password='test-operator-password-2026',origins=['https://example.invalid'],store=store)
        self.client=TestClient(app,base_url='https://example.invalid');self.addCleanup(self.client.close)
    def test_search_and_cache(self):
        payload={'results':[{'country_code':'IN','name':'Pune','admin1':'Maharashtra','latitude':18.5,'longitude':73.8},{'country_code':'US','name':'Pune','latitude':18.5,'longitude':73.8}]}
        with patch.object(api,'get_json',return_value=payload) as get:
            r=self.client.get('/api/nationwide/search?q=Pune');self.assertEqual(r.status_code,200);self.assertEqual(len(r.json()['results']),1)
            self.assertEqual(self.client.get('/api/nationwide/search?q=Pune').json()['cache_status'],'cached');self.assertEqual(get.call_count,1)
    def test_estimate_and_forecasts(self):
        now=datetime.now(timezone.utc).replace(minute=0,second=0,microsecond=0)
        rows={now+timedelta(hours=i):{k:20 for k in aqi.KEYS} for i in range(-24,74)}
        with patch.object(api,'load_air',return_value=(rows,17.4,78.5)) as get:
            url='/api/nationwide/estimate?latitude=17.385&longitude=78.4867';r=self.client.get(url);self.assertEqual(r.status_code,200);self.assertEqual(len(r.json()['forecasts']),7);self.assertIsNotNone(r.json()['current']['aqi']);self.assertEqual(self.client.get(url).json()['cache_status'],'cached');self.assertEqual(get.call_count,1)
    def test_invalid_coords_and_write(self):
        self.assertEqual(self.client.get('/api/nationwide/estimate?latitude=0&longitude=0').status_code,422)
        self.assertEqual(self.client.post('/api/nationwide/estimate',headers={'Origin':'https://example.invalid'}).status_code,401)
    def test_budget(self):
        api.DAY=int(api.time()//86400);api.COUNT=300
        with patch.object(api,'get_json') as get:
            self.assertEqual(self.client.get('/api/nationwide/search?q=Pune').status_code,503);get.assert_not_called()
    def test_stale_cache(self):
        api.CACHE[('geo','pune')]=(api.monotonic()-90000,[])
        import httpx
        with patch.object(api,'get_json',side_effect=httpx.ReadTimeout('timeout')):
            self.assertEqual(self.client.get('/api/nationwide/search?q=Pune').json()['cache_status'],'stale-cache')
    def test_provider_error(self):
        import httpx
        with patch.object(api,'get_json',side_effect=httpx.ReadTimeout('timeout')):
            self.assertEqual(self.client.get('/api/nationwide/search?q=Pune').status_code,503)
