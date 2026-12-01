import os
import threading
import time
import unittest
from contextlib import asynccontextmanager
from unittest.mock import patch
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from app.cloud_runtime import DeferredApplication, configure_cloud


class RuntimeTests(unittest.TestCase):
    def make_client(self, failure=False):
        release = threading.Event()
        started = threading.Event()
        stopped = threading.Event()
        disposed = threading.Event()
        calls = []
        @asynccontextmanager
        async def lifespan(app):
            started.set()
            try:
                yield {"marker": "ready"}
            finally:
                stopped.set()
        app = FastAPI(lifespan=lifespan)
        @app.get('/api/private')
        def private(request: Request):
            return {"marker": request.state.marker}
        def loader():
            calls.append(1)
            if not release.wait(3):
                raise RuntimeError("test gate timed out")
            if failure:
                raise RuntimeError("secret-do-not-expose")
            return app, disposed.set
        wrapper = DeferredApplication(loader)
        client = TestClient(wrapper)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        self.addCleanup(release.set)
        return client, release, started, stopped, disposed, calls

    def wait_status(self, client, status):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            response = client.get('/ready')
            if response.json()['status'] == status:
                return response
            time.sleep(.01)
        self.fail('runtime state did not reach ' + status)

    def test_liveness_before_model(self):
        c, release, started, *_ = self.make_client()
        r = c.get('/health')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['status'], 'loading')
        self.assertFalse(started.is_set())

    def test_readiness_and_fail_closed(self):
        c, *_ = self.make_client()
        self.assertEqual(c.get('/ready').status_code, 503)
        r = c.post('/api/private', json={'x':1})
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.headers['retry-after'], '5')

    def test_inner_lifespan_and_forwarding(self):
        c, release, started, stopped, disposed, calls = self.make_client()
        c.get('/health'); release.set()
        self.assertEqual(self.wait_status(c, 'ready').status_code, 200)
        self.assertTrue(started.is_set())
        self.assertEqual(c.get('/api/private').json(), {'marker':'ready'})
        self.assertEqual(len(calls), 1)

    def test_shutdown(self):
        stopped = threading.Event()
        disposed = threading.Event()
        @asynccontextmanager
        async def lifespan(app):
            yield
            stopped.set()
        app = FastAPI(lifespan=lifespan)
        with TestClient(DeferredApplication(lambda: (app, disposed.set))) as c:
            self.wait_status(c, 'ready')
        self.assertTrue(stopped.is_set())
        self.assertTrue(disposed.is_set())

    def test_error_does_not_expose_details_or_retry(self):
        c, release, _, _, _, calls = self.make_client(failure=True)
        c.get('/health'); release.set()
        self.assertEqual(self.wait_status(c, 'error').status_code, 503)
        r = c.get('/api/private')
        self.assertEqual(r.status_code, 503)
        self.assertNotIn('secret-do-not-expose', r.text)
        self.assertEqual(len(calls), 1)

    def test_head(self):
        c, *_ = self.make_client()
        r = c.head('/health')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, b'')

    def test_config_missing(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError): configure_cloud()

    def config(self):
        return dict(DATABASE_URL='fake-url', OPENWEATHER_API_KEY='fake-key',
                    AIRSENSE_OPERATOR_PASSWORD='not-a-real-password',
                    AIRSENSE_ALLOWED_ORIGINS='https://example.invalid')

    def test_config_forces_security(self):
        with patch.dict(os.environ, {**self.config(), 'AIRSENSE_SECURITY':'off', 'MODEL_PATH':'bad'}, clear=True):
            configure_cloud()
            self.assertEqual(os.environ['AIRSENSE_SECURITY'], 'on')
            self.assertEqual(os.environ['AIRSENSE_CLOUD_MODE'], 'on')
            self.assertEqual(os.environ['AIRSENSE_SECURE_COOKIE'], 'true')
            self.assertEqual(os.environ['DATA_MODE'], 'live')
            self.assertNotIn('MODEL_PATH', os.environ)

    def test_config_rejects_http_origin(self):
        with patch.dict(os.environ, {**self.config(), 'AIRSENSE_ALLOWED_ORIGINS':'http://example.invalid'}, clear=True):
            with self.assertRaises(RuntimeError): configure_cloud()

    def test_config_rejects_path_origin(self):
        with patch.dict(os.environ, {**self.config(), 'AIRSENSE_ALLOWED_ORIGINS':'https://example.invalid/path'}, clear=True):
            with self.assertRaises(RuntimeError): configure_cloud()

if __name__ == '__main__':
    unittest.main()