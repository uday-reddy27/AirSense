"""V2.1 access policy and no-write public API regression tests."""
import os
import unittest
from unittest.mock import Mock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from app.security import install_security, PUBLIC_READ_PATHS, PUBLIC_POST_PATHS, MAX_BODY_BYTES

ORIGIN = 'https://airsense.example.invalid'
PASSWORD = 'test-operator-password-2026'


class PublicPolicyTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {'AIRSENSE_PUBLIC_ACCESS': 'on', 'AIRSENSE_CLOUD_MODE': 'off'})
        env.start()
        self.addCleanup(env.stop)
        self.store = Mock()
        self.store.allow_request.return_value = True
        self.store.is_valid.return_value = False
        app = FastAPI()
        for path in PUBLIC_READ_PATHS - {'/api/auth/status'}:
            app.add_api_route(path, lambda: {'ok': True}, methods=['GET'])
        for path in PUBLIC_POST_PATHS:
            app.add_api_route(path, lambda: {'ok': True}, methods=['POST'])
        for path in ['/api/history', '/api/ops/worker', '/api/ops/provider-cache', '/api/ops/scheduler', '/api/ops/scheduler/view', '/monitoring', '/api/temporal/forecast', '/api/new-route']:
            app.add_api_route(path, lambda: {'ok': True}, methods=['GET'])
        app.add_api_route('/api/monitor', lambda: {'ok': True}, methods=['POST'])
        self.security = install_security(app, enabled=True, password=PASSWORD, origins=[ORIGIN], store=self.store)
        self.client = TestClient(app, base_url=ORIGIN)
        self.addCleanup(self.client.close)

    def test_all_public_reads_without_session(self):
        for path in PUBLIC_READ_PATHS:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.client.get('/api/auth/status').json(), {'enabled': True, 'authenticated': False, 'public_access': True})

    def test_private_routes_fail_closed(self):
        for path in ['/api/history', '/api/ops/worker', '/api/ops/provider-cache', '/api/ops/scheduler', '/api/ops/scheduler/view', '/monitoring', '/docs', '/openapi.json', '/api/temporal/forecast', '/api/new-route']:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post('/api/monitor', headers={'Origin': ORIGIN}).status_code, 401)
        self.assertEqual(self.client.post('/api/cities', headers={'Origin': ORIGIN}).status_code, 401)

    def test_public_posts_require_origin_and_limit_body(self):
        for path in PUBLIC_POST_PATHS:
            self.assertEqual(self.client.post(path).status_code, 403)
            self.assertEqual(self.client.post(path, headers={'Origin': 'https://evil.invalid'}).status_code, 403)
            self.assertEqual(self.client.post(path, headers={'Origin': ORIGIN}, content=b'x'*(MAX_BODY_BYTES+1)).status_code, 413)
            self.assertEqual(self.client.post(path, headers={'Origin': ORIGIN}).status_code, 200)

    def test_rate_budget_and_failure(self):
        self.store.allow_request.side_effect = lambda scope, subject, limit, window: scope != 'public-provider'
        response = self.client.get('/api/observations', headers={'X-Forwarded-For': '192.0.2.1'})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers['retry-after'], '60')
        self.assertEqual(self.store.allow_request.call_args.args, ('public-provider', 'operator-global', 12, 60))
        self.assertEqual(self.client.get('/api/cities').status_code, 200)
        self.store.allow_request.side_effect = OperationalError('sql', {}, Exception('secret'))
        response = self.client.get('/api/cities')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('secret', response.text)

    def test_security_cannot_be_disabled(self):
        with self.assertRaises(RuntimeError):
            install_security(FastAPI(), enabled=False)

    def test_operator_still_can_access_private_api(self):
        self.store.create_session.return_value = 'mock-token'
        self.store.is_valid.side_effect = lambda token: token == 'mock-token'
        self.assertEqual(self.client.post('/api/auth/login', headers={'Origin': ORIGIN}, json={'password': PASSWORD}).status_code, 200)
        self.assertEqual(self.client.get('/api/history').status_code, 200)


class PublicHandlerTests(unittest.TestCase):
    # Import lazily: existing test suite configures its database in test_api.
    def test_manual_prediction_does_not_persist(self):
        from app import main, weather
        from app.schemas import ManualPrediction
        from app.model import FEATURES
        from types import SimpleNamespace
        model = Mock()
        model.predict.return_value = [123.0]
        bundle = {'model': model, 'info': {'features': FEATURES, 'training_source': 'test'}}
        with patch.object(main.app.state, 'security', SimpleNamespace(public_access=True)), patch.object(main.app.state, 'bundle', bundle, create=True), patch.object(main.db, 'save') as save:
            result = main.predict(ManualPrediction(city='Delhi', measurements=weather.demo('Delhi')['measurements']))
            self.assertEqual(result['aqi'], 123)
            self.assertIsNone(result['id'])
            self.assertFalse(result['persisted'])
            save.assert_not_called()

    def test_public_temporal_cache_only(self):
        from app import main
        from types import SimpleNamespace
        from fastapi import HTTPException
        with patch.object(main.app.state, 'security', SimpleNamespace(public_access=True)), patch.object(main, 'MODE', 'live'), patch.object(main, 'model_version', return_value='test'), patch.object(main, 'cached_forecast', return_value={'id': 1, 'reused': True}) as cache, patch.object(main, 'get_or_generate') as generate:
            self.assertEqual(main.run_temporal('Delhi')['id'], 1)
            self.assertEqual(cache.call_args.args[0], 'Delhi')
            self.assertTrue(cache.call_args.kwargs['scheduled_read'])
            cache.return_value = None
            with self.assertRaises(HTTPException) as error:
                main.run_temporal('Delhi')
            self.assertEqual(error.exception.status_code, 404)
            generate.assert_not_called()

    def test_public_monitoring_message_sanitized(self):
        from app import monitoring
        from types import SimpleNamespace
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        row = SimpleNamespace(id=1, city='Delhi', started_at=now, finished_at=now, status='error', message='internal secret', forecast_id=None)
        with patch.dict(os.environ, {'AIRSENSE_PUBLIC_ACCESS': 'on'}):
            self.assertEqual(monitoring.serialize_log(row)['message'], 'Forecast unavailable')


if __name__ == '__main__':
    unittest.main()
