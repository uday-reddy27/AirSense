import unittest

from app.reconcile_cloud import (
    compare_records,
    forecast_conflicts
)


# ==================================================
# 1. DATABASE RECONCILIATION TESTS
# ==================================================

class ReconciliationTests(unittest.TestCase):

    def test_identical_records(self):

        source = {
            1: {"id": 1, "aqi": 100}
        }

        target = {
            1: {"id": 1, "aqi": 100}
        }

        result = compare_records(
            source,
            target
        )

        self.assertEqual(
            result["matching_count"],
            1
        )

        self.assertEqual(
            result["missing_ids"],
            []
        )

        self.assertEqual(
            result["conflicting_ids"],
            []
        )


    def test_missing_records(self):

        source = {
            1: {"id": 1, "aqi": 100},
            2: {"id": 2, "aqi": 150}
        }

        target = {
            1: {"id": 1, "aqi": 100}
        }

        result = compare_records(
            source,
            target
        )

        self.assertEqual(
            result["missing_ids"],
            [2]
        )


    def test_cloud_only_records_preserved(self):

        source = {
            1: {"id": 1, "aqi": 100}
        }

        target = {
            1: {"id": 1, "aqi": 100},
            3: {"id": 3, "aqi": 200}
        }

        result = compare_records(
            source,
            target
        )

        self.assertEqual(
            result["cloud_only_ids"],
            [3]
        )

        self.assertEqual(
            result["conflicting_ids"],
            []
        )


    def test_conflicting_records(self):

        source = {
            1: {"id": 1, "aqi": 100}
        }

        target = {
            1: {"id": 1, "aqi": 180}
        }

        result = compare_records(
            source,
            target
        )

        self.assertEqual(
            result["conflicting_ids"],
            [1]
        )

        self.assertEqual(
            result["matching_count"],
            0
        )


    def test_empty_databases(self):

        result = compare_records(
            {},
            {}
        )

        self.assertEqual(
            result["local_count"],
            0
        )

        self.assertEqual(
            result["cloud_count"],
            0
        )

        self.assertEqual(
            result["missing_ids"],
            []
        )


    def test_forecast_unique_key_conflict(self):

        source = {
            10: {
                "id": 10,
                "city": "Hyderabad",
                "observed_at": "2026-11-30T12:00:00+00:00",
                "model_version": "model-1"
            }
        }

        target = {
            20: {
                "id": 20,
                "city": "Hyderabad",
                "observed_at": "2026-11-30T12:00:00+00:00",
                "model_version": "model-1"
            }
        }

        conflicts = forecast_conflicts(
            source,
            target,
            [10]
        )

        self.assertEqual(
            conflicts,
            [(10, 20)]
        )


    def test_forecast_unique_key_valid(self):

        source = {
            10: {
                "id": 10,
                "city": "Delhi",
                "observed_at": "2026-11-30T12:00:00+00:00",
                "model_version": "model-1"
            }
        }

        target = {
            20: {
                "id": 20,
                "city": "Hyderabad",
                "observed_at": "2026-11-30T12:00:00+00:00",
                "model_version": "model-1"
            }
        }

        conflicts = forecast_conflicts(
            source,
            target,
            [10]
        )

        self.assertEqual(
            conflicts,
            []
        )


if __name__ == "__main__":

    unittest.main(
        verbosity=2
    )