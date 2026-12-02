"""Tests for AirSense scheduler-aware health reporting."""

import unittest

from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from starlette.testclient import TestClient

from app.scheduler_health import (
    CITIES,
    expected_slot,
    next_cycle,
    build_status,
    render_dashboard,
    WorkerStatusAlias
)


UTC = timezone.utc


def timestamp(hour=17, minute=25):

    return datetime(
        2026,
        12,
        2,
        hour,
        minute,
        tzinfo=UTC
    )


def completed_rows(slot, cities=CITIES):

    return [

        {

            "slot_utc": slot,

            "city": city,

            "forecast_id": index + 1,

            "outcome": "saved",

            "completed_at": (
                slot + timedelta(minutes=15)
            )
        }

        for index, city in enumerate(cities)
    ]


class SchedulerHealthTests(unittest.TestCase):

    def test_grace_period(self):

        self.assertEqual(

            expected_slot(
                timestamp(17, 19)
            ),

            timestamp(16, 0)
        )


    def test_grace_deadline(self):

        self.assertEqual(

            expected_slot(
                timestamp(17, 20)
            ),

            timestamp(17, 0)
        )


    def test_next_cycle(self):

        self.assertEqual(

            next_cycle(
                timestamp(17, 25)
            ),

            timestamp(18, 10)
        )


    def test_complete_cycle(self):

        rows = completed_rows(
            timestamp(17, 0)
        )

        result = build_status(

            timestamp(17, 25),

            rows
        )

        self.assertTrue(
            result["fresh"]
        )

        self.assertEqual(

            result["state"],

            "scheduled_healthy"
        )

        self.assertEqual(
            result["completed_cities"],
            6
        )

        self.assertEqual(
            result["missing_cities"],
            []
        )


    def test_partial_cycle(self):

        rows = completed_rows(

            timestamp(17, 0),

            CITIES[:4]
        )

        result = build_status(

            timestamp(17, 25),

            rows
        )

        self.assertFalse(
            result["fresh"]
        )

        self.assertEqual(

            result["state"],

            "scheduled_partial"
        )

        self.assertEqual(

            result["missing_cities"],

            ["Chennai", "Kolkata"]
        )


    def test_no_recent_runs(self):

        result = build_status(

            timestamp(17, 25),

            []
        )

        self.assertFalse(
            result["fresh"]
        )

        self.assertEqual(

            result["state"],

            "scheduled_no_recent_runs"
        )


    def test_overdue_cycle(self):

        rows = completed_rows(
            timestamp(16, 0)
        )

        result = build_status(

            timestamp(17, 25),

            rows
        )

        self.assertFalse(
            result["fresh"]
        )

        self.assertEqual(

            result["state"],

            "scheduled_overdue"
        )


    def test_current_cycle_not_due(self):

        rows = completed_rows(
            timestamp(16, 0)
        )

        rows += completed_rows(

            timestamp(17, 0),

            CITIES[:1]
        )

        result = build_status(

            timestamp(17, 16),

            rows
        )

        self.assertTrue(
            result["fresh"]
        )

        self.assertEqual(
            result["completed_cities"],
            6
        )

        self.assertEqual(
            result["current_slot_completed"],
            1
        )

        self.assertEqual(
            result["last_24_hours"]["completed"],
            6
        )


    def test_full_24_hour_coverage(self):

        current = timestamp(17, 0)

        rows = []

        for offset in range(24):

            slot = current - timedelta(
                hours=offset
            )

            rows.extend(
                completed_rows(slot)
            )

        result = build_status(

            timestamp(17, 25),

            rows
        )

        summary = result["last_24_hours"]

        self.assertEqual(
            summary["completed"],
            144
        )

        self.assertEqual(
            summary["coverage_percent"],
            100.0
        )

        self.assertEqual(
            summary["missing"],
            0
        )

        self.assertEqual(

            len(result["hourly_history"]),

            24
        )


    def test_disabled_scheduler(self):

        result = build_status(

            timestamp(),

            [],

            enabled=False
        )

        self.assertFalse(
            result["fresh"]
        )

        self.assertEqual(

            result["state"],

            "scheduled_disabled"
        )

        self.assertIsNone(
            result["next_run_at"]
        )


    def test_html_dashboard(self):

        result = build_status(

            timestamp(),

            completed_rows(
                timestamp(17, 0)
            )
        )

        html = render_dashboard(result)

        self.assertIn(
            "Scheduled Monitoring",
            html
        )

        self.assertIn(
            "Hyderabad",
            html
        )

        self.assertIn(
            "Scheduled Healthy",
            html
        )


    def test_worker_alias_enabled(self):

        app = FastAPI()

        @app.get("/api/ops/worker")
        def worker():

            return {"mode": "continuous"}

        @app.get("/api/ops/scheduler")
        def scheduler():

            return {"mode": "scheduled"}

        with TestClient(

            WorkerStatusAlias(
                app,
                enabled=True
            )

        ) as client:

            result = client.get(
                "/api/ops/worker"
            )

            self.assertEqual(

                result.json()["mode"],

                "scheduled"
            )


    def test_worker_alias_disabled(self):

        app = FastAPI()

        @app.get("/api/ops/worker")
        def worker():

            return {"mode": "continuous"}

        @app.get("/api/ops/scheduler")
        def scheduler():

            return {"mode": "scheduled"}

        with TestClient(

            WorkerStatusAlias(
                app,
                enabled=False
            )

        ) as client:

            result = client.get(
                "/api/ops/worker"
            )

            self.assertEqual(

                result.json()["mode"],

                "continuous"
            )


if __name__ == "__main__":

    unittest.main(verbosity=2)