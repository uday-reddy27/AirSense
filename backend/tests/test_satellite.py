import os
import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch,Mock
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app import satellite_api as api
from app.security import install_security

END=datetime(2026,12,9,tzinfo=timezone.utc)
def row(end=END,mean=0.00008,total=25,missing=5):
    return {'interval':{'from':api.utc(end-timedelta(days=1)),'to':api.utc(end)},'outputs':{'default':{'bands':{'B0':{'stats':{'mean':mean,'min':mean,'max':mean,'sampleCount':total,'noDataCount':missing}}}}}}

class ParsingTests(unittest.TestCase):
    def test_bounds(self): self.assertEqual(api.bounds(17.385,78.4867),[78.4,17.3,78.6,17.5])
    def test_invalid_bounds(self):
        for a,b in [(0,0),(float('nan'),78),(17,float('inf')),(True,78)]:
            with self.assertRaises(HTTPException):api.bounds(a,b)
    def test_request_contract(self):
        for band,(_,qa) in api.PRODUCTS.items():
            p=api.payload(api.bounds(17.385,78.4867),band,END)
            self.assertEqual(p['input']['data'][0]['type'],'sentinel-5p-l2');self.assertEqual(p['input']['data'][0]['processing']['minQa'],qa)
            self.assertIn(f's.{band}',p['aggregation']['evalscript']);self.assertIn('dataMask',p['aggregation']['evalscript']);self.assertEqual(p['aggregation']['aggregationInterval']['of'],'P1D');self.assertEqual(p['aggregation']['width'],5)
    def test_daily_missing(self):
        d=api.parse({'status':'OK','data':[row()]},END);self.assertEqual(len(d),7);self.assertEqual(d[-1]['valid_samples'],20);self.assertEqual(d[0]['status'],'not_returned');self.assertIsNone(d[0]['mean'])
    def test_no_data(self):
        d=api.parse({'data':[row(mean=None,missing=25)]},END);self.assertEqual(d[-1]['status'],'no_data');self.assertIsNone(d[-1]['mean'])
    def test_negative_preserved(self):self.assertEqual(api.parse({'data':[row(mean=-0.00001)]},END)[-1]['mean'],-0.00001)
    def test_invalid_response(self):
        for d in [{'data':[row(total=25,missing=26)]},{'data':[row(mean=float('nan'))]},{'data':[row(),row()]},{'data':[row(END+timedelta(days=1))]},{'data':[{}]},{'data':None},{'status':'ERROR','data':[]}]:
            with self.assertRaises(HTTPException):api.parse(d,END)

class ApiTests(unittest.TestCase):
    def setUp(self):
        api.CACHE.clear();api.TOKEN=None;api.DAY=api.MONTH=None;api.DAILY=api.MONTHLY=api.BLOCK=0
        env=patch.dict(os.environ,{'CDSE_CLIENT_ID':'mock-client','CDSE_CLIENT_SECRET':'mock-secret','AIRSENSE_PUBLIC_ACCESS':'on','AIRSENSE_CLOUD_MODE':'off'});env.start();self.addCleanup(env.stop)
        app=FastAPI();app.include_router(api.router);store=Mock();store.allow_request.return_value=True;store.is_valid.return_value=False
        install_security(app,enabled=True,password='test-operator-password-2026',origins=['https://example.invalid'],store=store)
        self.client=TestClient(app,base_url='https://example.invalid');self.addCleanup(self.client.close)
        self.url='/api/satellite/daily?latitude=17.385&longitude=78.4867&product=NO2'
    def test_cache_and_oauth(self):
        now=datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
        with patch.object(api,'request',side_effect=[{'access_token':'mock-token','expires_in':600},{'data':[row(now)]},{'data':[]}]) as req:
            d=self.client.get(self.url);self.assertEqual(d.status_code,200,d.text);self.assertEqual(d.json()['rows'][-1]['valid_samples'],20);self.assertNotIn('mock-token',d.text);self.assertNotIn('mock-secret',d.text)
            self.assertEqual(self.client.get(self.url).json()['cache_status'],'cached');self.assertEqual(req.call_count,2)
            self.assertEqual(self.client.get(self.url.replace('NO2','CO')).status_code,200);self.assertEqual(req.call_count,3)
    def test_disabled(self):
        with patch.dict(os.environ,{'CDSE_CLIENT_SECRET':''}),patch.object(api,'request') as req:
            self.assertFalse(self.client.get('/api/satellite/status').json()['configured']);self.assertEqual(self.client.get(self.url).status_code,503);req.assert_not_called()
    def test_cloud_disabled(self):
        with patch.dict(os.environ,{'AIRSENSE_CLOUD_MODE':'on'}):self.assertFalse(api.configured())
    def test_validation_and_write(self):
        self.assertEqual(self.client.get(self.url.replace('NO2','invalid')).status_code,422);self.assertEqual(self.client.get(self.url.replace('17.385','0')).status_code,422);self.assertEqual(self.client.post('/api/satellite/daily',headers={'Origin':'https://example.invalid'}).status_code,401);self.assertEqual(self.client.get('/api/satellite/private').status_code,401)
    def test_budget(self):
        now=datetime.now(timezone.utc);api.DAY=now.date();api.MONTH=(now.year,now.month);api.DAILY=20
        with patch.object(api,'request') as req:self.assertEqual(self.client.get(self.url).status_code,503);req.assert_not_called()
    def test_monthly_budget(self):
        now=datetime.now(timezone.utc);api.MONTH=(now.year,now.month);api.MONTHLY=120
        with patch.object(api,'request') as req:self.assertEqual(self.client.get(self.url).status_code,503);req.assert_not_called()
    def test_token_response(self):
        with patch.object(api,'request',return_value={'access_token':'mock-secret','expires_in':0}):self.assertEqual(self.client.get(self.url).status_code,502)
    def test_transport_secret_redaction(self):
        for code in [401,429,500]:
            response=httpx.Response(code,request=httpx.Request('POST',api.TOKEN_URL))
            with patch.object(api.httpx,'Client') as c:
                c.return_value.__enter__.return_value.stream.return_value.__enter__.return_value=response
                with self.assertRaises(HTTPException) as e:api.request(api.TOKEN_URL,data={'client_secret':'mock-secret'})
                self.assertNotIn('mock-secret',e.exception.detail)
                if code==429:self.assertGreater(api.BLOCK,api.monotonic())

if __name__=='__main__': unittest.main()
