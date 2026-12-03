"""AirSense scheduler integration tests using isolated PostgreSQL."""

import json
import os
import unittest

from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from app import database as db
from app import operations
from app import forecast_store

# Register monitoring ORM models before creating tables.
from app import monitoring

from app.scheduled_monitor import (
    run_scheduled_city,
    LOCK_NAMESPACE,
    LOCK_RESOURCE
)

from app.scheduler_health import read_status


# ==================================================
# 1. TEST CONFIGURATION
# ==================================================

TEST_DATABASE = "airsense_scheduler_test"

MODEL_VERSION = "a" * 64

REQUIRED_TABLES = {
    "predictions",
    "temporal_forecasts",
    "monitoring_logs",
    "worker_heartbeat",
    "auth_sessions",
    "auth_rate_limits"
}


@unittest.skipUnless(
    os.getenv("AIRSENSE_RUN_PG_SCHEDULER_TESTS") == "1",
    "PostgreSQL scheduler integration tests are opt-in"
)
class ScheduledPostgreSQLTests(unittest.TestCase):

    # ==================================================
    # 2. INITIALIZE ISOLATED TEST DATABASE
    # ==================================================

    @classmethod
    def setUpClass(cls):

        from app.container_runtime import (
            configure_database
        )

        from app.security_store import (
            PostgreSQLSecurityStore
        )

        with patch.dict(os.environ):

            configure_database()

            url = make_url(
                os.environ["DATABASE_URL"]
            ).set(
                database=TEST_DATABASE
            )

        # Never allow integration tests to target
        # Neon or the actual application database.

        if (
            url.host != "db"
            or url.database != TEST_DATABASE
            or url.username != "airsense_user"
        ):

            raise RuntimeError(
                "Unsafe scheduler integration database"
            )

        cls.engine = create_engine(
            url,
            pool_size=3,
            max_overflow=0,
            pool_pre_ping=True,
            hide_parameters=True
        )

        cls.addClassCleanup(
            cls.engine.dispose
        )

        with cls.engine.connect() as connection:

            actual = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            if actual != TEST_DATABASE:

                raise RuntimeError(
                    "Incorrect scheduler test database"
                )

        print()
        print("Initializing scheduler test database")

        # ----------------------------------------------
        # Register and create application tables
        # ----------------------------------------------

        registered_tables = set(
            db.Base.metadata.tables
        )

        required_models = {
            "predictions",
            "temporal_forecasts",
            "monitoring_logs",
            "worker_heartbeat"
        }

        missing_models = (
            required_models - registered_tables
        )

        if missing_models:

            raise RuntimeError(
                "Missing registered ORM models: "
                + ", ".join(sorted(missing_models))
            )

        db.Base.metadata.create_all(
            cls.engine
        )

        print("Application ORM tables created")

        # ----------------------------------------------
        # Create authentication tables
        # ----------------------------------------------

        store = PostgreSQLSecurityStore(
            cls.engine
        )

        store.initialize()

        print("Security storage initialized")

        # ----------------------------------------------
        # Verify all migration dependencies
        # ----------------------------------------------

        available_tables = set(
            inspect(cls.engine).get_table_names(
                schema="public"
            )
        )

        missing_tables = (
            REQUIRED_TABLES - available_tables
        )

        if missing_tables:

            raise RuntimeError(
                "Missing database tables: "
                + ", ".join(sorted(missing_tables))
            )

        print("All required database tables verified")

        # ----------------------------------------------
        # Apply scheduler migration
        # ----------------------------------------------

        migration_path = (
            Path(__file__).resolve().parent.parent
            / "app"
            / "sql"
            / "001_scheduled_monitoring.sql"
        )

        if not migration_path.is_file():

            raise RuntimeError(
                "Scheduler migration file missing"
            )

        migration = migration_path.read_text(
            encoding="utf-8"
        )

        with cls.engine.begin() as connection:

            for statement in migration.split(";"):

                if statement.strip():

                    connection.exec_driver_sql(
                        statement
                    )

        if not inspect(cls.engine).has_table(
            "scheduled_monitoring_runs",
            schema="public"
        ):

            raise RuntimeError(
                "Scheduler migration failed"
            )

        print("Scheduler migration completed")
        print("Isolated PostgreSQL database ready")
        print()

    # ==================================================
    # 3. RESET ONLY THE ISOLATED TEST DATABASE
    # ==================================================

    def reset_database(self):

        with self.engine.begin() as connection:

            database_name = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            if database_name != TEST_DATABASE:

                raise RuntimeError(
                    "Refusing to reset non-test database"
                )

            # Delete dependent records first.

            for table in (
                "scheduled_monitoring_runs",
                "monitoring_logs",
                "temporal_forecasts",
                "auth_sessions",
                "auth_rate_limits"
            ):

                connection.execute(
                    text(f"DELETE FROM public.{table}")
                )

    # ==================================================
    # 4. PREPARE EACH TEST
    # ==================================================

    def setUp(self):

        self.reset_database()

        self.addCleanup(
            self.reset_database
        )

        for attribute, value in (
            ("engine", self.engine),
            ("CLOUD_MODE", True),
            ("DATABASE_BACKEND", "postgresql")
        ):

            patcher = patch.object(
                db,
                attribute,
                value
            )

            patcher.start()

            self.addCleanup(
                patcher.stop
            )

        version_patch = patch.object(
            forecast_store,
            "model_version",
            return_value=MODEL_VERSION
        )

        version_patch.start()

        self.addCleanup(
            version_patch.stop
        )

        self.forecast_id = (
            self.create_test_forecast()
        )

        self.provider = Mock(
            return_value={
                "forecast_id": self.forecast_id,
                "reused": False
            }
        )

        provider_patch = patch.object(
            operations,
            "get_or_generate",
            self.provider
        )

        provider_patch.start()

        self.addCleanup(
            provider_patch.stop
        )

    # ==================================================
    # 5. CREATE A SIMULATED FORECAST
    # ==================================================

    def create_test_forecast(self):

        now = datetime.now(
            timezone.utc
        )

        observed = now.replace(
            minute=0,
            second=0,
            microsecond=0
        ).isoformat()

        with self.engine.begin() as connection:

            record_id = connection.execute(

                text(
                    """
                    INSERT INTO public.temporal_forecasts (
                        city,
                        observed_at,
                        model_version,
                        created_at,
                        payload
                    )
                    VALUES (
                        :city,
                        :observed_at,
                        :version,
                        :created_at,
                        CAST(:payload AS json)
                    )
                    RETURNING id
                    """
                ),

                {
                    "city": "Hyderabad",
                    "observed_at": observed,
                    "version": MODEL_VERSION,
                    "created_at": now,
                    "payload": json.dumps({
                        "city": "Hyderabad",
                        "current_aqi": 100,
                        "predicted_aqi": 120
                    })
                }

            ).scalar_one()

        return int(record_id)

    # ==================================================
    # 6. COUNT SCHEDULER RECORDS
    # ==================================================

    def counts(self):

        with self.engine.connect() as connection:

            ledger = connection.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.scheduled_monitoring_runs
                    """
                )
            ).scalar_one()

            logs = connection.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM public.monitoring_logs
                    """
                )
            ).scalar_one()

        return int(ledger), int(logs)

    # ==================================================
    # TEST 1 — SUCCESS AND DUPLICATE PREVENTION
    # ==================================================

    def test_success_and_idempotency(self):

        first = run_scheduled_city(
            "hyderabad"
        )

        self.assertEqual(
            first["status"],
            "completed"
        )

        self.assertEqual(
            first["forecast_id"],
            self.forecast_id
        )

        second = run_scheduled_city(
            "hyderabad"
        )

        self.assertEqual(
            second["status"],
            "already_completed"
        )

        self.assertEqual(
            first["slot_utc"],
            second["slot_utc"]
        )

        self.assertEqual(
            self.counts(),
            (1, 1)
        )

        self.provider.assert_called_once_with(
            "Hyderabad"
        )

        with self.engine.connect() as connection:

            invalid = connection.execute(

                text(
                    """
                    SELECT COUNT(*)
                    FROM scheduled_monitoring_runs s

                    LEFT JOIN temporal_forecasts f
                        ON f.id = s.forecast_id

                    LEFT JOIN monitoring_logs m
                        ON m.id = s.monitoring_log_id

                    WHERE f.id IS NULL
                       OR m.id IS NULL
                       OR m.forecast_id
                           IS DISTINCT FROM s.forecast_id
                       OR f.city IS DISTINCT FROM s.city
                       OR m.city IS DISTINCT FROM s.city
                    """
                )

            ).scalar_one()

        self.assertEqual(
            invalid,
            0
        )

    # ==================================================
    # TEST 2 — POSTGRESQL LOCK CONTENTION
    # ==================================================

    def test_scheduler_lock_contention(self):

        with self.engine.begin() as connection:

            connection.execute(

                text(
                    """
                    SELECT pg_advisory_xact_lock(
                        :namespace,
                        :resource
                    )
                    """
                ),

                {
                    "namespace": LOCK_NAMESPACE,
                    "resource": LOCK_RESOURCE
                }
            )

            result = run_scheduled_city(
                "hyderabad"
            )

            self.assertEqual(
                result["status"],
                "busy"
            )

        self.provider.assert_not_called()

        self.assertEqual(
            self.counts(),
            (0, 0)
        )

    # ==================================================
    # TEST 3 — PROVIDER FAILURE HANDLING
    # ==================================================

    def test_provider_failure(self):

        self.provider.side_effect = RuntimeError(
            "Mock provider failure"
        )

        result = run_scheduled_city(
            "hyderabad"
        )

        self.assertEqual(
            result["status"],
            "error"
        )

        self.assertEqual(
            self.counts(),
            (0, 1)
        )

        with self.engine.connect() as connection:

            status = connection.execute(
                text(
                    """
                    SELECT status
                    FROM public.monitoring_logs
                    """
                )
            ).scalar_one()

        self.assertEqual(
            status,
            "error"
        )

    # ==================================================
    # TEST 4 — DATABASE HEALTH REPORT
    # ==================================================

    def test_scheduler_health_report(self):

        result = run_scheduled_city(
            "hyderabad"
        )

        self.assertEqual(
            result["status"],
            "completed"
        )

        health = read_status(
            enabled=True,
            configured=True
        )

        self.assertEqual(
            health["mode"],
            "scheduled"
        )

        self.assertEqual(
            len(health["cities"]),
            6
        )

        city = next(
            row
            for row in health["cities"]
            if row["city"] == "Hyderabad"
        )

        self.assertIsNotNone(
            city["last_success_at"]
        )

        self.assertEqual(
            health["last_24_hours"]["expected"],
            144
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)