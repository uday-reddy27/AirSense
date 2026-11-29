
import csv
import io
import unittest

from datetime import (
    datetime,
    timedelta,
    timezone
)

from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import database as db
from app import analytics

from app.forecast_store import TemporalRecord
from app.monitoring import MonitoringLog


class AnalyticsTests(unittest.TestCase):

    # ==============================================
    # 1. ISOLATED TEST DATABASE
    # ==============================================

    def setUp(self):

        engine = create_engine(

            "sqlite://",

            poolclass=StaticPool,

            connect_args={

                "check_same_thread": False
            }
        )

        self.addCleanup(
            engine.dispose
        )

        engine_patch = patch.object(

            db,

            "engine",

            engine
        )

        version_patch = patch.object(

            analytics,

            "model_version",

            return_value="a" * 64
        )

        engine_patch.start()

        version_patch.start()

        self.addCleanup(
            engine_patch.stop
        )

        self.addCleanup(
            version_patch.stop
        )

        db.Base.metadata.create_all(
            engine
        )

        app = FastAPI()

        app.include_router(
            analytics.router
        )

        self.client = TestClient(app)

        self.addCleanup(
            self.client.close
        )


        # Create controlled historical test records.

        timestamp = datetime(

            2025,

            1,

            1,

            12,

            tzinfo=timezone.utc
        )

        with Session(engine) as session:

            for offset, current, predicted, version in [

                (0, 100, 130, "a"),

                (24, 120, 140, "a"),

                (1, 90, 99, "a"),

                (25, 98, 105, "b")

            ]:

                observed = (

                    timestamp

                    + timedelta(hours=offset)
                )

                session.add(

                    TemporalRecord(

                        city="Hyderabad",

                        observed_at=observed.isoformat(),

                        model_version=version * 64,

                        created_at=(

                            observed

                            + timedelta(hours=1)
                        ),

                        payload={

                            "current_aqi": current,

                            "predicted_aqi": predicted,

                            "target_at": (

                                observed

                                + timedelta(hours=24)

                            ).isoformat(),

                            "category": "Moderate",

                            "measurements": {

                                "pm25": 30
                            }
                        }
                    )
                )

            session.add(

                MonitoringLog(

                    city="Hyderabad",

                    started_at=timestamp,

                    finished_at=timestamp,

                    status="saved",

                    message="test"
                )
            )

            session.commit()

        self.query = (

            "?start=2025-01-01"

            "&end=2025-01-01"

            "&city=Hyderabad"
        )


    # ==============================================
    # 2. TEST EXACT OUTCOME MATCHING
    # ==============================================

    def test_matching_and_version(self):

        response = self.client.get(

            "/api/analytics/summary"

            + self.query
        )

        self.assertEqual(

            response.status_code,

            200
        )

        result = response.json()

        self.assertEqual(

            result["summary"]["count"],

            2
        )

        self.assertEqual(

            result["evaluation"]["matched"],

            1
        )

        self.assertEqual(

            result["evaluation"]["missing_outcome"],

            1
        )

        self.assertEqual(

            result["evaluation"]["mae"],

            10
        )

        self.assertEqual(

            result["evaluation"]["persistence_mae"],

            20
        )

        self.assertEqual(

            result["evaluation"]["improvement_percent"],

            50
        )

        self.assertEqual(

            result["monitoring"][0]["success_rate"],

            100
        )


    # ==============================================
    # 3. TEST CSV REPORT EXPORT
    # ==============================================

    def test_export(self):

        response = self.client.get(

            "/api/analytics/export"

            + self.query
        )

        self.assertEqual(

            response.status_code,

            200
        )

        rows = list(

            csv.DictReader(

                io.StringIO(

                    response.text.lstrip("\ufeff")
                )
            )
        )

        self.assertEqual(

            len(rows),

            2
        )

        self.assertEqual(

            float(rows[0]["outcome"]),

            120
        )

        self.assertEqual(

            rows[1]["outcome"],

            ""
        )

        self.assertEqual(

            float(rows[0]["absolute_error"]),

            10
        )


    # ==============================================
    # 4. TEST INVALID DATES AND EMPTY RESULTS
    # ==============================================

    def test_invalid_dates_and_empty(self):

        response = self.client.get(

            "/api/analytics/summary"

            "?start=2025-01-01"

            "&end=2025-05-01"
        )

        self.assertEqual(

            response.status_code,

            422
        )

        empty = self.client.get(

            "/api/analytics/summary"

            "?start=2025-01-01"

            "&end=2025-01-01"

            "&city=Delhi"

        ).json()

        self.assertEqual(

            empty["summary"]["count"],

            0
        )

        self.assertIsNone(

            empty["evaluation"]["mae"]
        )

        self.assertIsNone(

            empty["monitoring"][0]["success_rate"]
        )


if __name__ == "__main__":

    unittest.main()