import os
import unittest
import uuid

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import (
    create_engine,
    select,
    update,
    func,
    text
)

from sqlalchemy.engine import make_url


@unittest.skipUnless(
    os.getenv(
        "AIRSENSE_RUN_PG_SECURITY_TESTS"
    ) == "1",

    "PostgreSQL security integration tests are opt-in"
)
class PostgreSQLSecurityStoreTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        from app.container_runtime import (
            configure_database
        )

        from app.security_store import (
            PostgreSQLSecurityStore
        )

        configure_database()

        url = make_url(
            os.environ["DATABASE_URL"]
        ).set(
            database="airsense_security_test"
        )

        if url.host != "db":

            raise RuntimeError(
                "Tests require the local Docker database"
            )

        cls.engine = create_engine(

            url,

            pool_pre_ping=True,

            pool_size=5,

            max_overflow=5,

            hide_parameters=True
        )

        cls.second_engine = create_engine(

            url,

            pool_pre_ping=True,

            hide_parameters=True
        )

        with cls.engine.connect() as connection:

            database = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            if database != "airsense_security_test":

                raise RuntimeError(
                    "Unsafe integration test database"
                )

        cls.store = PostgreSQLSecurityStore(
            cls.engine
        )

        cls.second_store = PostgreSQLSecurityStore(
            cls.second_engine
        )

        cls.store.initialize()

        cls.second_store.initialize()


    @classmethod
    def tearDownClass(cls):

        cls.engine.dispose()

        cls.second_engine.dispose()


    # ----------------------------------------------
    # Test 1: Database connectivity
    # ----------------------------------------------

    def test_health(self):

        result = self.store.health()

        self.assertEqual(
            result["status"],
            "ok"
        )

        self.assertTrue(
            result["persistent_sessions"]
        )

        self.assertTrue(
            result["distributed_rate_limits"]
        )


    # ----------------------------------------------
    # Test 2: Session creation
    # ----------------------------------------------

    def test_session_creation(self):

        token = self.store.create_session()

        self.addCleanup(
            self.store.revoke_session,
            token
        )

        self.assertTrue(
            self.store.is_valid(token)
        )

        self.assertEqual(
            len(token),
            43
        )


    # ----------------------------------------------
    # Test 3: Shared sessions
    # ----------------------------------------------

    def test_cross_instance_session(self):

        token = self.store.create_session()

        self.addCleanup(
            self.store.revoke_session,
            token
        )

        self.assertTrue(
            self.second_store.is_valid(token)
        )


    # ----------------------------------------------
    # Test 4: Session revocation
    # ----------------------------------------------

    def test_session_revocation(self):

        token = self.store.create_session()

        self.assertTrue(
            self.store.is_valid(token)
        )

        self.assertTrue(
            self.second_store.revoke_session(token)
        )

        self.assertFalse(
            self.store.is_valid(token)
        )


    # ----------------------------------------------
    # Test 5: Invalid tokens
    # ----------------------------------------------

    def test_invalid_sessions(self):

        self.assertFalse(
            self.store.is_valid(None)
        )

        self.assertFalse(
            self.store.is_valid("")
        )

        self.assertFalse(
            self.store.is_valid("invalid-token")
        )

        self.assertFalse(
            self.store.is_valid("a" * 43)
        )


    # ----------------------------------------------
    # Test 6: Token hashes in database
    # ----------------------------------------------

    def test_token_hash_storage(self):

        from app.security_store import (
            auth_sessions,
            hash_token
        )

        token = self.store.create_session()

        self.addCleanup(
            self.store.revoke_session,
            token
        )

        token_hash = hash_token(token)

        with self.engine.connect() as connection:

            stored = connection.execute(

                select(
                    auth_sessions.c.token_hash
                ).where(

                    auth_sessions.c.token_hash
                    == token_hash
                )

            ).scalar_one()

        self.assertNotEqual(
            stored,
            token
        )

        self.assertEqual(
            len(stored),
            64
        )


    # ----------------------------------------------
    # Test 7: Session expiration
    # ----------------------------------------------

    def test_expired_session(self):

        from app.security_store import (
            auth_sessions,
            hash_token
        )

        token = self.store.create_session()

        self.addCleanup(
            self.store.revoke_session,
            token
        )

        with self.engine.begin() as connection:

            connection.execute(

                update(auth_sessions).where(

                    auth_sessions.c.token_hash
                    == hash_token(token)

                ).values(

                    created_at=(
                        func.statement_timestamp()
                        - text("INTERVAL '2 hours'")
                    ),

                    expires_at=(
                        func.statement_timestamp()
                        - text("INTERVAL '1 hour'")
                    )
                )
            )

        self.assertFalse(
            self.second_store.is_valid(token)
        )


    # ----------------------------------------------
    # Test 8: Rate limit enforcement
    # ----------------------------------------------

    def test_rate_limit(self):

        subject = uuid.uuid4().hex

        for _ in range(3):

            self.assertTrue(

                self.store.allow_request(

                    "login",
                    subject,
                    limit=3
                )
            )

        self.assertFalse(

            self.second_store.allow_request(

                "login",
                subject,
                limit=3
            )
        )


    # ----------------------------------------------
    # Test 9: Concurrent distributed rate limits
    # ----------------------------------------------

    def test_concurrent_rate_limit(self):

        subject = uuid.uuid4().hex

        def request(index):

            store = (

                self.store
                if index % 2 == 0
                else self.second_store
            )

            return store.allow_request(

                "concurrency-test",

                subject,

                limit=5,

                window_seconds=3600
            )

        with ThreadPoolExecutor(
            max_workers=10
        ) as executor:

            results = list(
                executor.map(
                    request,
                    range(20)
                )
            )

        self.assertEqual(
            sum(results),
            5
        )

        self.assertEqual(
            results.count(False),
            15
        )


    # ----------------------------------------------
    # Test 10: Rate limit reset
    # ----------------------------------------------

    def test_rate_limit_reset(self):

        from app.security_store import (
            auth_rate_limits,
            hash_bucket
        )

        subject = uuid.uuid4().hex

        self.assertTrue(

            self.store.allow_request(

                "reset-test",
                subject,
                limit=1
            )
        )

        self.assertFalse(

            self.store.allow_request(

                "reset-test",
                subject,
                limit=1
            )
        )

        with self.engine.begin() as connection:

            connection.execute(

                update(auth_rate_limits).where(

                    auth_rate_limits.c.bucket_key
                    == hash_bucket(
                        "reset-test",
                        subject
                    )

                ).values(

                    expires_at=(
                        func.statement_timestamp()
                        - text("INTERVAL '1 second'")
                    )
                )
            )

        self.assertTrue(

            self.second_store.allow_request(

                "reset-test",
                subject,
                limit=1
            )
        )


    # ----------------------------------------------
    # Test 11: Expired record cleanup
    # ----------------------------------------------

    def test_cleanup(self):

        from app.security_store import (
            auth_sessions,
            auth_rate_limits,
            hash_token,
            hash_bucket
        )

        token = self.store.create_session()

        subject = uuid.uuid4().hex

        self.store.allow_request(

            "cleanup-test",
            subject,
            limit=1
        )

        with self.engine.begin() as connection:

            connection.execute(

                update(auth_sessions).where(

                    auth_sessions.c.token_hash
                    == hash_token(token)

                ).values(

                    created_at=(
                        func.statement_timestamp()
                        - text("INTERVAL '2 hours'")
                    ),

                    expires_at=(
                        func.statement_timestamp()
                        - text("INTERVAL '1 hour'")
                    )
                )
            )

            connection.execute(

                update(auth_rate_limits).where(

                    auth_rate_limits.c.bucket_key
                    == hash_bucket(
                        "cleanup-test",
                        subject
                    )

                ).values(

                    expires_at=(
                        func.statement_timestamp()
                        - text("INTERVAL '1 second'")
                    )
                )
            )

        result = self.store.cleanup()

        self.assertGreaterEqual(
            result["expired_sessions"],
            1
        )

        self.assertGreaterEqual(
            result["expired_rate_limits"],
            1
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)