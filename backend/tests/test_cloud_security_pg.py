"""Opt-in HTTP integration against the isolated local Docker test database."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, text
from sqlalchemy.engine import make_url

from app.security import COOKIE_NAME
from test_cloud_security import ORIGIN, login, make_app


@unittest.skipUnless(os.getenv("AIRSENSE_RUN_PG_SECURITY_TESTS") == "1",
                     "PostgreSQL security integration tests are opt-in")
class CloudSecurityPostgreSQLTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.container_runtime import configure_database
        from app.persistent_security import CappedPostgreSQLSecurityStore
        with patch.dict(os.environ):
            configure_database()
            url = make_url(os.environ["DATABASE_URL"]).set(database="airsense_security_test")
        if url.host != "db" or url.database != "airsense_security_test":
            raise RuntimeError("Only the isolated local Docker test database is permitted")
        cls.engines = [create_engine(url, pool_pre_ping=True, hide_parameters=True) for _ in range(2)]
        for engine in cls.engines:
            cls.addClassCleanup(engine.dispose)
            with engine.connect() as connection:
                if connection.execute(text("SELECT current_database()")).scalar_one() != "airsense_security_test":
                    raise RuntimeError("Unsafe integration test database")
        cls.stores = [CappedPostgreSQLSecurityStore(engine) for engine in cls.engines]
        for store in cls.stores:
            store.initialize()

    def reset(self):
        from app.security_store import auth_sessions, auth_rate_limits
        with self.engines[0].begin() as connection:
            connection.execute(delete(auth_sessions))
            connection.execute(delete(auth_rate_limits))

    def setUp(self):
        self.reset()
        self.addCleanup(self.reset)
        env = patch.dict(os.environ, {"AIRSENSE_CLOUD_MODE": "off"})
        env.start()
        self.addCleanup(env.stop)
        self.a, self.b = [TestClient(make_app(store), base_url=ORIGIN) for store in self.stores]
        self.addCleanup(self.a.close)
        self.addCleanup(self.b.close)

    def test_session_survives_instance_replacement(self):
        self.assertEqual(login(self.a).status_code, 200)
        token = self.a.cookies.get(COOKIE_NAME)
        self.b.cookies.set(COOKIE_NAME, token)
        self.assertEqual(self.b.get("/api/private").status_code, 200)
        self.assertEqual(self.b.post("/api/auth/logout", headers={"Origin": ORIGIN}).status_code, 200)
        self.assertEqual(self.a.get("/api/private").status_code, 401)

    def test_login_limit_shared_across_instances(self):
        for index in range(5):
            self.assertEqual(login(self.a if index % 2 else self.b, "incorrect").status_code, 401)
        self.assertEqual(login(self.b).status_code, 429)

    def test_expensive_limit_shared_across_instances(self):
        self.assertEqual(login(self.a).status_code, 200)
        self.b.cookies.set(COOKIE_NAME, self.a.cookies.get(COOKIE_NAME))
        for index in range(12):
            client = self.a if index % 2 else self.b
            self.assertEqual(client.post("/api/temporal/run", headers={"Origin": ORIGIN}).status_code, 200)
        self.assertEqual(self.b.post("/api/temporal/run", headers={"Origin": ORIGIN}).status_code, 429)

    def test_global_session_capacity_concurrent(self):
        from app.persistent_security import MAX_CLOUD_SESSIONS
        for _ in range(MAX_CLOUD_SESSIONS - 1):
            self.assertIsNotNone(self.stores[0].create_session())
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda i: self.stores[i % 2].create_session(), range(4)))
        self.assertEqual(sum(token is not None for token in results), 1)
        self.assertIsNone(self.stores[0].create_session())


if __name__ == "__main__":
    unittest.main()