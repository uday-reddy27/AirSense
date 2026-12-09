import os
import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import Mock,patch
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from app import openaq_api as api
from app.security import install_security

NOW=datetime(2026,12,9,10,tzinfo=timezone.utc)
def dt(t): return {'utc':t.isoformat()}
def loc(i=17,lat=17.4,lon=78.5,code='IN',mobile=False):
    return dict(id=i,name='Example station (mock)',country={'code':code},isMobile=mobile,isMonitor=True,coordinates={'latitude':lat,'longitude':lon},provider={'name':'Example provider'},owner={'name':'Example owner'},datetimeLast=dt(NOW),sensors=[{'id':n,'parameter':{'name':k,'units':'µg/m³','displayName':k}} for n,k in [(1,'pm25'),(2,'pm10'),(3,'o3')]],licenses=[{'id':1,'name':'Example license','attribution':{'name':'Example publisher','url':'https://example.invalid'}}])
def payload(rows): return {'meta':{'found':len(rows)},'results':rows}
def hour(p,t,value=45,coverage=100,flag=False):
    return {'parameter':{'name':p['parameter'],'units':p['unit']},'value':value,'period':{'datetimeFrom':dt(t-timedelta(hours=1)),'datetimeTo':dt(t)},'coverage':{'percentCoverage':coverage,'percentComplete':coverage},'flagInfo':{'hasFlags':flag}}

class DataTests(unittest.TestCase):
    def test_station(self):
        s=api.station(loc());self.assertEqual(s['provider'],'Example provider');self.assertEqual(s['licenses'][0]['attribution'],'Example publisher');self.assertEqual(s['sensors'][0]['pollutant'],'pm2_5')
    def test_mobile_foreign_rejected(self):
        self.assertIsNone(api.station(loc(code='US')));self.assertIsNone(api.station(loc(mobile=True)));self.assertIsNone(api.station(loc(lat=999)))
    def test_mass(self):
        for u in ['µg/m³','μg/m³','ug/m3']:self.assertEqual(api.mass(2,u),2)
        self.assertEqual(api.mass(.2,'mg/m³'),200)
        for v,u in [(1,'ppm'),(1,'ppb'),(-1,'ug/m3'),(True,'ug/m3'),(float('nan'),'ug/m3')]:self.assertIsNone(api.mass(v,u))
    def test_distance(self):self.assertAlmostEqual(api.distance(0,0,0,1),111.195,places=2)
    def test_latest_identity_and_time(self):
        def r(sid=1,lid=17,t=NOW,v=15):return {'sensorsId':sid,'locationsId':lid,'datetime':dt(t),'value':v}
        rows=api.latest_rows(payload([r(),r(99),r(lid=3),r(2,t=NOW+timedelta(hours=1)),r(3,t=NOW-timedelta(hours=4))]),api.station(loc()),NOW)
        self.assertEqual([x['id'] for x in rows],[1,3]);self.assertEqual(rows[1]['freshness'],'stale')
    def test_latest_conflict(self):
        r={'sensorsId':1,'locationsId':17,'datetime':dt(NOW),'value':15};self.assertEqual(api.latest_rows(payload([r,dict(r,value=20)]),api.station(loc()),NOW),[])
    def test_hourly_validation(self):
        p=api.station(loc())['sensors'][0];rows=[hour(p,NOW),hour(p,NOW-timedelta(hours=1),coverage=50),hour(p,NOW-timedelta(hours=2),flag=True),hour(p,NOW+timedelta(hours=1))]
        result=api.hourly_rows(payload(rows),p,NOW-timedelta(hours=24),NOW);self.assertEqual([x['eligible'] for x in result],[False,False,True])
    def test_hourly_conflict(self):
        p=api.station(loc())['sensors'][0];self.assertEqual(api.hourly_rows(payload([hour(p,NOW),hour(p,NOW,46)]),p,NOW-timedelta(hours=24),NOW),[])
    def series(self):
        out={}
        for p in api.station(loc())['sensors']:
            rows=[hour(p,NOW-timedelta(hours=i),45) for i in range(24)]
            out[p['pollutant']]=api.hourly_rows(payload(rows),p,NOW-timedelta(hours=24),NOW)
        return out
    def test_aqi(self):
        d=api.station_index(self.series(),NOW);self.assertEqual(d['aqi'],75);self.assertEqual(d['dominant'],['pm2_5']);self.assertEqual(len(d['pollutants']),3)
    def test_insufficient_and_stale(self):
        series=self.series();series.pop('pm2_5');self.assertIsNone(api.station_index(series,NOW)['aqi']);self.assertIsNone(api.station_index(self.series(),NOW+timedelta(hours=4))['aqi'])
    def test_alignment(self):
        series=self.series();series['ozone']=series['ozone'][:-1];self.assertIsNone(api.station_index(series,NOW)['aqi'])
    def test_bad_time_and_unit(self):
        p=api.station(loc())['sensors'][0];r=hour(p,NOW);r['period']['datetimeTo']={'utc':'2026-12-09T10:00:00'};self.assertEqual(api.hourly_rows(payload([r]),p,NOW-timedelta(hours=24),NOW),[])
        r=hour(p,NOW);r['parameter']['units']='ppm';self.assertEqual(api.hourly_rows(payload([r]),p,NOW-timedelta(hours=24),NOW),[])

class ApiTests(unittest.TestCase):
    def setUp(self):
        api.CACHE.clear();api.EVENTS.clear();api.DAY=-1;api.COUNT=0;api.BLOCK=0
        env=patch.dict(os.environ,{'OPENAQ_API_KEY':'mock-secret','AIRSENSE_PUBLIC_ACCESS':'on','AIRSENSE_CLOUD_MODE':'off'});env.start();self.addCleanup(env.stop)
        app=FastAPI();app.include_router(api.router);store=Mock();store.allow_request.return_value=True;store.is_valid.return_value=False
        install_security(app,enabled=True,password='test-operator-password-2026',origins=['https://example.invalid'],store=store)
        self.client=TestClient(app,base_url='https://example.invalid');self.addCleanup(self.client.close)
    def test_disabled(self):
        with patch.dict(os.environ,{'OPENAQ_API_KEY':''}),patch.object(api,'request') as req:
            self.assertFalse(self.client.get('/api/openaq/status').json()['configured']);self.assertEqual(self.client.get('/api/openaq/nearby?latitude=17.4&longitude=78.5').status_code,503);req.assert_not_called()
    def test_nearby_and_cache(self):
        with patch.object(api,'request',return_value=payload([loc(),loc(18,17.41,78.51),loc(19,19,79),loc(20,17.4,78.5,'US')])) as req:
            url='/api/openaq/nearby?latitude=17.401&longitude=78.501';d=self.client.get(url).json();self.assertEqual([s['id'] for s in d['results']],[17,18]);self.assertEqual(self.client.get(url).json()['cache_status'],'cached');self.assertEqual(req.call_count,1);self.assertEqual(req.call_args.args[1]['coordinates'],'17.40,78.50')
    def test_partial(self):
        data=payload([loc()]);data['meta']['found']='>100';
        with patch.object(api,'request',return_value=data):self.assertTrue(self.client.get('/api/openaq/nearby?latitude=17.4&longitude=78.5').json()['partial'])
    def test_invalid_and_private(self):
        self.assertEqual(self.client.get('/api/openaq/nearby?latitude=0&longitude=78.5').status_code,422);self.assertEqual(self.client.post('/api/openaq/nearby',headers={'Origin':'https://example.invalid'}).status_code,401);self.assertEqual(self.client.get('/api/openaq/unknown').status_code,401)
    def test_station_latest(self):
        now=datetime.now(timezone.utc);row={'locationsId':17,'sensorsId':1,'datetime':dt(now-timedelta(minutes=5)),'value':42}
        with patch.object(api,'request',side_effect=[payload([loc()]),payload([row])]):
            d=self.client.get('/api/openaq/station?location_id=17').json();self.assertEqual(d['readings'][0]['freshness'],'recent')
    def test_sensor_ownership(self):
        with patch.object(api,'request',return_value=payload([loc()])) as req:
            self.assertEqual(self.client.get('/api/openaq/history?location_id=17&sensor_id=99').status_code,404);self.assertEqual(req.call_count,1)
    def test_foreign_station(self):
        with patch.object(api,'request',return_value=payload([loc(code='US')])) as req:
            self.assertEqual(self.client.get('/api/openaq/station?location_id=17').status_code,404);self.assertEqual(req.call_count,1)
    def test_budget(self):
        api.DAY=int(api.time()//86400);api.COUNT=200
        with patch.object(api,'request') as req:
            self.assertEqual(self.client.get('/api/openaq/nearby?latitude=17.4&longitude=78.5').status_code,503);req.assert_not_called()
    def test_calculated(self):
        now=datetime.now(timezone.utc).replace(minute=0,second=0,microsecond=0);s=api.station(loc())
        responses=[payload([loc()])]+[payload([hour(p,now-timedelta(hours=i)) for i in range(24)]) for p in s['sensors']]
        with patch.object(api,'request',side_effect=responses) as req:
            d=self.client.get('/api/openaq/aqi?location_id=17').json();self.assertEqual(d['estimate']['aqi'],75);self.assertEqual(req.call_count,4)
    def test_ambiguous(self):
        row=loc();row['sensors'].append({'id':4,'parameter':{'name':'pm25','units':'µg/m³'}})
        with patch.object(api,'request',return_value=payload([row])) as req:
            d=self.client.get('/api/openaq/aqi?location_id=17').json();self.assertIn('pm2_5',d['excluded_ambiguous']);self.assertIsNone(d['estimate']['aqi']);self.assertEqual(req.call_count,1)

class TransportTests(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{'OPENAQ_API_KEY':'secret-value'});env.start();self.addCleanup(env.stop)
    def test_redacts_auth(self):
        import httpx
        r=httpx.Response(401,request=httpx.Request('GET','https://api.openaq.org/v3/locations'))
        with patch.object(api.httpx,'Client') as c:
            c.return_value.__enter__.return_value.stream.return_value.__enter__.return_value=r
            with self.assertRaises(HTTPException) as e:api.request('/locations',{})
            self.assertEqual(e.exception.status_code,503);self.assertNotIn('secret-value',e.exception.detail)
    def test_rate_cooldown(self):
        import httpx
        r=httpx.Response(429,request=httpx.Request('GET','https://api.openaq.org/v3/locations'))
        with patch.object(api.httpx,'Client') as c:
            c.return_value.__enter__.return_value.stream.return_value.__enter__.return_value=r
            with self.assertRaises(HTTPException):api.request('/locations',{})
            self.assertGreater(api.BLOCK,api.monotonic());api.BLOCK=0
