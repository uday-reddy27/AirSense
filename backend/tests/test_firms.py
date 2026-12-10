"""FIRMS parser, redaction and public snapshot contract; no network or real keys."""
import os
import unittest
from datetime import date,timedelta
from unittest.mock import Mock,patch

import httpx
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from app import firms_api as firms, environment_cloud as cloud
from app.security import install_security

END=date(2026,12,10)
HEADER=b'latitude,longitude,acq_date,acq_time,confidence,frp,daynight\n'
ROW=b'17.4,78.5,2026-12-09,0320,n,12.4,N\n'
KEY='x'*32

class ParserTests(unittest.TestCase):
    def parse(self,body):return firms.parse_csv(body,'Hyderabad',END)
    def test_valid_record_and_window(self):
        result=self.parse(HEADER+ROW);self.assertEqual(result['count'],1);self.assertEqual(result['from_date'],'2026-12-08');self.assertEqual(result['to_date_exclusive'],'2026-12-10');self.assertEqual(result['detections'][0]['acquired_at'],'2026-12-09T03:20:00+00:00');self.assertEqual(result['detections'][0]['frp_mw'],12.4)
    def test_empty_header_not_error_body(self):self.assertEqual(self.parse(HEADER)['count'],0)
    def test_bad_header(self):
        for body in (b'',b'Invalid MAP_KEY',b'<html>error</html>',b'latitude,longitude\n'):
            with self.subTest(body=body),self.assertRaises(ValueError):self.parse(body)
    def test_invalid_rows(self):
        for row in [ROW.replace(b'17.4',b'nan'),ROW.replace(b'78.5',b'99'),ROW.replace(b'12-09',b'12-10'),ROW.replace(b'0320',b'2460'),ROW.replace(b',n,',b',99,'),ROW.replace(b',N\n',b',X\n'),ROW.replace(b',N\n',b'\n'),ROW.replace(b',N\n',b',N,extra\n')]:
            with self.subTest(row=row),self.assertRaises(ValueError):self.parse(HEADER+row)
    def test_invalid_frp_missing_not_zero(self):
        for frp in [b'',b'-1',b'nan',b'inf']:
            self.assertIsNone(self.parse(HEADER+ROW.replace(b'12.4',frp))['detections'][0]['frp_mw'])
    def test_exact_duplicate_and_conflict(self):
        self.assertEqual(self.parse(HEADER+ROW+ROW)['count'],1)
        with self.assertRaises(ValueError):self.parse(HEADER+ROW+ROW.replace(b'12.4',b'13'))
    def test_display_cap_preserves_count(self):
        body=HEADER+b''.join(f'17.{i:03d},78.5,2026-12-09,0320,h,1,N\n'.encode() for i in range(300))
        result=self.parse(body);self.assertEqual(result['count'],300);self.assertEqual(len(result['detections']),250);self.assertEqual(result['confidence_counts']['h'],300);self.assertTrue(result['truncated'])
    def test_snapshot_slots_no_collision(self):
        keys=[firms.snapshot_key(region,END-timedelta(days=i)) for region in firms.REGIONS for i in range(3)]
        self.assertEqual(len(set(cloud.slot_for(k,"firms") for k in keys)),21)
        self.assertTrue(all(len(k)==64 for k in keys))
    def test_body_row_limit(self):
        with patch.object(firms,'MAX_BODY',10),self.assertRaises(ValueError):self.parse(HEADER+ROW)
        with patch.object(firms,'MAX_ROWS',1),self.assertRaises(ValueError):self.parse(HEADER+ROW+ROW)

class TransportTests(unittest.TestCase):
    def fetch(self,status,body):
        def response(req):
            self.assertIn('/VIIRS_NOAA20_NRT/',req.url.path);self.assertTrue(req.url.path.endswith('/2/2026-12-08'));return httpx.Response(status,content=body)
        client=httpx.Client(transport=httpx.MockTransport(response),follow_redirects=False)
        with patch.object(firms.httpx,'Client',return_value=client):return firms.fetch_snapshot(KEY,'Hyderabad',END)
    def test_request_and_parsing(self):self.assertEqual(self.fetch(200,HEADER+ROW)['count'],1)
    def test_http_errors_redact_key(self):
        for status in (401,403,429,500,302):
            with self.subTest(status=status),self.assertRaises(HTTPException) as ctx:self.fetch(status,KEY.encode())
            self.assertNotIn(KEY,str(ctx.exception.detail))
            if status==429:self.assertEqual(ctx.exception.headers['Retry-After'],'300')
    def test_200_error_body_rejected(self):
        with self.assertRaises(HTTPException) as ctx:self.fetch(200,b'Invalid map key: '+KEY.encode())
        self.assertNotIn(KEY,str(ctx.exception.detail))
    def test_invalid_key_no_request(self):
        with patch.object(firms.httpx,'Client') as client,self.assertRaises(HTTPException):firms.fetch_snapshot('../private','Hyderabad',END)
        client.assert_not_called()

class PublicTests(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{'AIRSENSE_PUBLIC_ACCESS':'on','AIRSENSE_CLOUD_MODE':'off','AIRSENSE_FIRMS_ENABLED':'on'});env.start();self.addCleanup(env.stop)
        app=FastAPI();app.include_router(firms.router)
        security=Mock();security.allow_request.return_value=True;security.is_valid.return_value=False
        install_security(app,enabled=True,password='test-only-password',origins=['https://example.invalid'],store=security)
        self.client=TestClient(app,base_url='https://example.invalid');self.addCleanup(self.client.close)
        self.db=Mock();self.db.get.return_value=(firms.parse_csv(HEADER+ROW,'Hyderabad',END),10)
        for obj,name,val in [(cloud,'store',self.db),(firms,'end_day',END),(firms,'fetch_snapshot',None)]:
            p=patch.object(obj,name,return_value=val);m=p.start();self.addCleanup(p.stop)
            if name=='fetch_snapshot':self.fetch=m
    def test_public_snapshot_never_fetches(self):
        r=self.client.get('/api/firms/snapshot');self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['cache_status'],'cached');self.assertEqual(self.db.get.call_args.args,('firms',firms.snapshot_key('Hyderabad',END)));self.fetch.assert_not_called()
    def test_old_snapshot_and_missing(self):
        self.db.get.side_effect=[None,(firms.parse_csv(HEADER+ROW,'Hyderabad',END),100)];self.assertEqual(self.client.get('/api/firms/snapshot').json()['cache_status'],'stale-cache')
        self.db.get.side_effect=None;self.db.get.return_value=None;self.assertEqual(self.client.get('/api/firms/snapshot').status_code,503);self.fetch.assert_not_called()
    def test_expired_and_db_failure(self):
        self.db.get.return_value=({},firms.MAX_AGE+1);self.assertEqual(self.client.get('/api/firms/snapshot').status_code,503)
        self.db.get.side_effect=RuntimeError('private database details');r=self.client.get('/api/firms/snapshot');self.assertEqual(r.status_code,503);self.assertNotIn('private database details',r.text)
    def test_off_and_status(self):
        with patch.object(cloud,'storage_ready',return_value=True):self.assertTrue(self.client.get('/api/firms/status').json()['configured'])
        with patch.dict(os.environ,{'AIRSENSE_FIRMS_ENABLED':'off'}):
            self.assertFalse(self.client.get('/api/firms/status').json()['configured']);self.assertEqual(self.client.get('/api/firms/snapshot').status_code,503)
        self.db.get.assert_not_called()
    def test_invalid_region_and_write_denied(self):
        self.assertEqual(self.client.get('/api/firms/snapshot?region=world').status_code,422)
        self.assertIn(self.client.post('/api/firms/snapshot').status_code,(401,403));self.fetch.assert_not_called()
