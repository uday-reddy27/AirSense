import os
import tempfile
import unittest
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import patch

TMP=tempfile.TemporaryDirectory()
os.environ['DATABASE_URL']='sqlite:///'+str(Path(TMP.name)/'test.db')
os.environ['DATA_MODE']='demo'
from fastapi.testclient import TestClient
from app.main import app
from app.model import category,FEATURES
from app import weather

class APITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context=TestClient(app); cls.client=cls.context.__enter__()
    @classmethod
    def tearDownClass(cls): cls.context.__exit__(None,None,None)
    def test_health_and_model(self):
        self.assertEqual(self.client.get('/api/health').json()['status'],'ok')
        m=self.client.get('/api/model').json(); self.assertEqual(m['horizon_hours'],24); self.assertEqual(m['features'],FEATURES)
    def test_monitor_and_history(self):
        r=self.client.post('/api/monitor',params={'city':'Hyderabad'}); self.assertEqual(r.status_code,200,r.text)
        d=r.json(); p=d['prediction']; self.assertEqual(d['source'],'demo'); self.assertIsNone(d['provider_aqi'])
        self.assertEqual(datetime.fromisoformat(p['target_at'])-datetime.fromisoformat(d['observed_at']),timedelta(hours=24))
        self.assertTrue(0<=p['aqi']<=500)
        h=self.client.get('/api/history',params={'city':'Hyderabad'}).json()['items']; self.assertIn(p['id'],[i['id'] for i in h])
    def test_manual_and_invalid(self):
        m=weather.demo('Delhi')['measurements']; data={'city':'Test','measurements':m}
        r=self.client.post('/api/predict',json=data); self.assertEqual(r.status_code,200,r.text); self.assertEqual(r.json()['source'],'manual')
        m['humidity']=101; self.assertEqual(self.client.post('/api/predict',json=data).status_code,422)
        m['humidity']=50; m['pm25']=-1; self.assertEqual(self.client.post('/api/predict',json=data).status_code,422)
    def test_unknown_city(self): self.assertEqual(self.client.post('/api/monitor?city=Atlantis').status_code,404)
    def test_categories(self): self.assertEqual([category(i) for i in (0,50,51,100,101,201,301,401,500)],['Good','Good','Satisfactory','Satisfactory','Moderate','Poor','Very poor','Severe','Severe'])
    def test_live_provider_mock(self):
        import asyncio
        import httpx
        def handler(req):
            if req.url.path.endswith('/direct'): data=[{'name':'Hyderabad','country':'IN','lat':17.3,'lon':78.4}]
            elif req.url.path.endswith('/weather'): data={'main':{'temp':27,'humidity':55,'pressure':1011},'wind':{'speed':3},'weather':[{'description':'clear sky'}]}
            else: data={'list':[{'dt':1700000000,'main':{'aqi':3},'components':{'pm2_5':45,'pm10':80,'no2':22,'so2':5,'co':300,'o3':25}}]}
            return httpx.Response(200,json=data)
        real=httpx.AsyncClient
        with patch.object(weather,'KEY','fake'),patch.object(weather.httpx,'AsyncClient',side_effect=lambda **kw:real(transport=httpx.MockTransport(handler),**kw)):
            result=asyncio.run(weather.live('Hyderabad,IN'))
        self.assertEqual(result['provider_aqi'],3); self.assertEqual(result['measurements']['co'],300); self.assertEqual(result['source'],'openweather')

if __name__=='__main__': unittest.main()
