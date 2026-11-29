
import unittest

from datetime import (
    datetime,
    timedelta,
    timezone
)

from unittest.mock import patch

from fastapi import FastAPI, HTTPException

from fastapi.testclient import TestClient

from sqlalchemy import create_engine

from sqlalchemy.pool import StaticPool

from app import database as db
from app import monitoring

from app.monitor_worker import next_run


class MonitoringTests(unittest.TestCase):

    # ==============================================
    # Initialize isolated test database
    # ==============================================

    def setUp(self):

        self.engine = create_engine(

            "sqlite://",

            poolclass=StaticPool,

            connect_args={
                "check_same_thread": False
            }
        )

        self.engine_patch = patch.object(
            db,
            "engine",
            self.engine
        )

        self.version_patch = patch(

            "app.forecast_store.model_version",

            return_value="a" * 64
        )

        self.engine_patch.start()

        self.version_patch.start()

        self.addCleanup(
            self.engine.dispose
        )

        self.addCleanup(
            self.engine_patch.stop
        )

        self.addCleanup(
            self.version_patch.stop
        )

        db.Base.metadata.create_all(
            self.engine
        )

        app = FastAPI()

        app.include_router(
            monitoring.router
        )

        self.client = TestClient(app)

        self.addCleanup(
            self.client.close
        )


    # ==============================================
    # Test hourly scheduling
    # ==============================================

    def test_schedule(self):

        now = datetime(

            2026,
            11,
            28,
            12,
            10,

            tzinfo=timezone.utc
        )

        self.assertEqual(

            next_run(now),

            now + timedelta(hours=1)
        )


    # ==============================================
    # Test monitoring, duplicates and alerts
    # ==============================================

    def test_monitoring_and_alerts(self):

        def forecast(city):

            # Simulate a single-city provider failure.

            if city == "Mumbai":

                raise HTTPException(
                    503,
                    "mock failure"
                )

            # Simulate threshold boundary cases.

            value = (

                201

                if city == "Delhi"

                else 200
            )

            return {

                "city": city,

                "observed_at": (
                    "2026-11-28T10:00:00+00:00"
                ),

                "target_at": (
                    "2026-11-29T10:00:00+00:00"
                ),

                "predicted_aqi": value,

                "category": (

                    "Poor"

                    if value == 201

                    else "Moderate"
                )
            }


        with patch.object(

            monitoring,

            "temporal_forecast",

            side_effect=forecast

        ):

            first = monitoring.run_cycle()

            second = monitoring.run_cycle()


        # First cycle creates five records.

        self.assertEqual(

            first,

            {
                "saved": 5,
                "reused": 0,
                "error": 1
            }
        )


        # Second cycle reuses the same records.

        self.assertEqual(

            second,

            {
                "saved": 0,
                "reused": 5,
                "error": 1
            }
        )


        # Each city attempt should be logged.

        logs = self.client.get(

            "/api/monitoring/logs"

        ).json()["items"]

        self.assertEqual(
            len(logs),
            12
        )


        # Only Delhi should cross the threshold.

        alerts = self.client.get(

            "/api/monitoring/alerts"

        ).json()["items"]

        self.assertEqual(
            len(alerts),
            1
        )

        self.assertEqual(

            alerts[0]["city"],

            "Delhi"
        )


        # A failed city should not stop the others.

        cities = self.client.get(

            "/api/monitoring/status"

        ).json()["cities"]

        self.assertEqual(
            len(cities),
            6
        )

        mumbai = next(

            city for city in cities

            if city["city"] == "Mumbai"
        )

        self.assertEqual(

            mumbai["status"],

            "error"
        )


        # Verify the monitoring dashboard route.

        self.assertEqual(

            self.client.get(
                "/monitoring"
            ).status_code,

            200
        )


if __name__ == "__main__":

    unittest.main()