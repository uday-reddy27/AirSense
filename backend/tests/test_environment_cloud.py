"""Cloud path tests without credentials or network; integration tests in test_provider_cache_pg."""
import os
import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import Mock,patch

import httpx
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from app import environment_cloud as cloud, nationwide_api as cams, openaq_api as openaq, satellite_api as satellite
from app.security import install_security


class StoreContractTests(unittest.TestCase):
    def setUp(self):
        self.db=Mock(); self.db.get.return_value=None; self.db.acquire.return_value='lease'; self.db.put.return_value=True
        self.patch=patch.object(cloud,'store',return_value=self.db);self.patch.start();self.addCleanup(self.patch.stop)
        self.load=Mock(return_value={'result':12})

    def run_cache(self,ttl=60,stale=0): return cloud.run('cams',['air',17.4,78.5],self.load,ttl,stale)

    def test_cache_hit(self):
        self.db.get.return_value=({'result':1},10)
        self.assertEqual(self.run_cache(),({'result':1},'cached',10));self.load.assert_not_called();self.db.acquire.assert_not_called()

    def test_miss(self):
        self.assertEqual(self.run_cache(),({'result':12},'provider',0))
        self.db.put.assert_called_once_with('cams',cloud.key_for(['air',17.4,78.5]),{'result':12},'lease')
        self.db.release.assert_called_once_with('cams','lease',0)

    def test_race_recheck(self):
        self.db.get.side_effect=[None,({'result':8},2)]
        self.assertEqual(self.run_cache(),({'result':8},'cached',2));self.load.assert_not_called();self.db.release.assert_called_once()

    def test_denied_never_calls_upstream(self):
        self.db.acquire.return_value=None
        with self.assertRaises(HTTPException) as e: self.run_cache()
        self.assertEqual(e.exception.status_code,503);self.load.assert_not_called()

    def test_stale_when_denied(self):
        self.db.get.return_value=({'result':1},80);self.db.acquire.return_value=None
        self.assertEqual(self.run_cache(stale=100),({'result':1},'stale-cache',80));self.load.assert_not_called()

    def test_expired_stale_rejected(self):
        self.db.get.return_value=({'result':1},101);self.db.acquire.return_value=None
        with self.assertRaises(HTTPException): self.run_cache(stale=100)

    def test_cooldown_and_stale(self):
        self.db.get.return_value=({'result':1},80)
        self.load.side_effect=HTTPException(503,'quota',headers={'Retry-After':'300'})
        self.assertEqual(self.run_cache(stale=100),({'result':1},'stale-cache',80));self.db.release.assert_called_once_with('cams','lease',300)

    def test_rejected_request_no_stale(self):
        self.db.get.return_value=({'result':1},80);self.load.side_effect=HTTPException(424,'rejected')
        with self.assertRaises(HTTPException) as e: self.run_cache(stale=100)
        self.assertEqual(e.exception.status_code,424);self.db.release.assert_called_once()

    def test_missing_migration_fails_closed(self):
        self.db.get.side_effect=RuntimeError('secret DB URL')
        with self.assertRaises(HTTPException) as e: self.run_cache()
        self.assertNotIn('secret',e.exception.detail);self.load.assert_not_called()

    def test_write_failure(self):
        self.db.put.side_effect=RuntimeError('secret DB URL')
        with self.assertRaises(HTTPException) as e: self.run_cache()
        self.assertNotIn('secret',e.exception.detail);self.db.release.assert_called_once()

    def test_unpersistable_result_explicit(self):
        self.db.put.return_value=False;self.assertEqual(self.run_cache()[1],'provider-uncached')

    def test_satellite_read_only_previous_day(self):
        self.db.get.side_effect=[None,({'result':1},100)]
        self.assertEqual(cloud.read_only('satellite',[['today'],['yesterday']],200),({'result':1},'stale-cache',100))
        self.db.acquire.assert_not_called();self.db.put.assert_not_called()

    def test_satellite_read_only_expired(self):
        self.db.get.return_value=({'result':1},201)
        with self.assertRaises(HTTPException): cloud.read_only('satellite',[['today']],200)
        self.db.acquire.assert_not_called()

    def test_deadline_blocks_new_provider_call(self):
        token=cloud.DEADLINE.set(0)
        try:
            with self.assertRaises(HTTPException): self.run_cache()
            self.load.assert_not_called();self.db.release.assert_called_once()
        finally: cloud.DEADLINE.reset(token)


class CloudRoutes(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{'AIRSENSE_PUBLIC_ACCESS':'on','AIRSENSE_CLOUD_MODE':'on','AIRSENSE_CLOUD_SATELLITE':'on','OPENAQ_API_KEY':'mock-key','CDSE_CLIENT_ID':'','CDSE_CLIENT_SECRET':''});env.start();self.addCleanup(env.stop)
        self.app=FastAPI()
        for api in (cams,openaq,satellite): self.app.include_router(api.router)
        sec=Mock();sec.allow_request.return_value=True;sec.is_valid.return_value=False
        install_security(self.app,enabled=True,password='test-operator-password-2026',origins=['https://example.invalid'],store=sec)
        self.client=TestClient(self.app,base_url='https://example.invalid');self.addCleanup(self.client.close)

    def test_cams_serialization(self):
        now=datetime.now(timezone.utc).replace(minute=0,second=0,microsecond=0)
        rows={now+timedelta(hours=i):{k:20 for k in cams.KEYS} for i in range(-24,74)}
        def run(provider,key,loader,ttl,stale):
            self.assertEqual(provider,'cams');data=loader();self.assertIsInstance(next(iter(data['rows'])),str)
            return data,'cached',1
        with patch.object(cloud,'run',side_effect=run),patch.object(cams,'load_air',return_value=(rows,17.4,78.5)):
            r=self.client.get('/api/nationwide/estimate?latitude=17.385&longitude=78.4867')
        self.assertEqual(r.status_code,200,r.text);self.assertEqual(len(r.json()['forecasts']),7)

    def test_cams_status_storage_only(self):
        with patch.object(cloud,'storage_ready',return_value=True),patch.object(cams,'get_json') as load:
            r=self.client.get('/api/nationwide/status');self.assertEqual(r.status_code,200);self.assertTrue(r.json()['configured']);load.assert_not_called()

    def test_openaq_cloud_cache(self):
        with patch.object(cloud,'run',return_value=({'results':[],'meta':{'found':0}},'cached',3)) as run,patch.object(openaq,'request') as load:
            r=self.client.get('/api/openaq/nearby?latitude=17.4&longitude=78.5');self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['cache_status'],'cached');self.assertEqual(run.call_args.args[0],'openaq');load.assert_not_called()

    def test_satellite_uses_snapshots_without_credentials(self):
        with patch.object(cloud,'storage_ready',return_value=True),patch.object(cloud,'read_only',return_value=({'product':'NO2','rows':[]},'stale-cache',10)) as read,patch.object(satellite,'request') as load:
            self.assertTrue(self.client.get('/api/satellite/status').json()['cloud_enabled'])
            r=self.client.get('/api/satellite/daily?latitude=17.385&longitude=78.4867');self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['cache_status'],'stale-cache');self.assertEqual(len(read.call_args.args[1]),3);load.assert_not_called()

    def test_satellite_missing_snapshot_does_not_process(self):
        with patch.object(cloud,'read_only',side_effect=HTTPException(503,'No prepared snapshot')),patch.object(satellite,'request') as load:
            self.assertEqual(self.client.get('/api/satellite/daily?latitude=17.385&longitude=78.4867').status_code,503);load.assert_not_called()

    def test_satellite_opt_in(self):
        with patch.dict(os.environ,{'AIRSENSE_CLOUD_SATELLITE':'off'}),patch.object(cloud,'read_only') as read:
            self.assertFalse(self.client.get('/api/satellite/status').json()['configured']);self.assertEqual(self.client.get('/api/satellite/daily?latitude=17.385&longitude=78.4867').status_code,503);read.assert_not_called()

    def test_public_routes_read_only(self):
        self.assertEqual(self.client.post('/api/satellite/daily',headers={'Origin':'https://example.invalid'}).status_code,401)
        self.assertEqual(self.client.post('/api/nationwide/status',headers={'Origin':'https://example.invalid'}).status_code,401)
        self.assertEqual(self.client.get('/api/environment/refresh').status_code,401)

    def test_timeout_policy(self):
        token=cloud.DEADLINE.set(cloud.monotonic()+10)
        try:
            timeout=cloud.provider_timeout(45,8);self.assertLessEqual(timeout.read,5);self.assertLessEqual(timeout.connect,3)
        finally: cloud.DEADLINE.reset(token)


if __name__=='__main__': unittest.main()
