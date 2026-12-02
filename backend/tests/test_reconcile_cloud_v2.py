import unittest

from app.reconcile_cloud_v2 import (
    canonical_payload,
    plan_predictions,
    plan_forecasts,
    plan_monitoring_logs,
    build_plan
)


def forecast(record_id, city, payload='{"aqi":100}'):

    return {

        "id": record_id,

        "city": city,

        "observed_at": "2026-12-02T16:00:00+00:00",

        "model_version": "model-v1",

        "created_at": "2026-12-02T16:10:00+00:00",

        "payload": payload
    }


def monitoring(record_id, forecast_id):

    return {

        "id": record_id,

        "city": "Hyderabad",

        "started_at": "2026-12-02T16:10:00+00:00",

        "finished_at": "2026-12-02T16:10:05+00:00",

        "status": "saved",

        "message": "New forecast saved",

        "forecast_id": forecast_id
    }


class ReconciliationV2Tests(unittest.TestCase):

    def test_json_key_order(self):

        left = '{"aqi":100,"city":"Delhi"}'

        right = '{"city":"Delhi","aqi":100.0}'

        self.assertEqual(

            canonical_payload(left),

            canonical_payload(right)
        )


    def test_json_boolean_not_number(self):

        self.assertNotEqual(

            canonical_payload('true'),

            canonical_payload('1')
        )


    def test_json_null_not_sql_null(self):

        self.assertNotEqual(

            canonical_payload('null'),

            canonical_payload(None)
        )


    def test_prediction_conflict(self):

        source = {

            1: {"id": 1, "aqi": 100}
        }

        target = {

            1: {"id": 1, "aqi": 200}
        }

        with self.assertRaises(RuntimeError):

            plan_predictions(
                source,
                target
            )


    def test_forecast_id_collision(self):

        source = {

            85: forecast(
                85,
                "Hyderabad"
            )
        }

        target = {

            85: forecast(
                85,
                "Delhi"
            )
        }

        inserts, mapping = plan_forecasts(

            source,

            target
        )

        self.assertEqual(
            len(inserts),
            1
        )

        self.assertEqual(
            mapping[85],
            86
        )

        self.assertEqual(
            inserts[0]["id"],
            86
        )

        self.assertEqual(
            target[85]["city"],
            "Delhi"
        )


    def test_same_forecast_different_ids(self):

        source = {

            85: forecast(
                85,
                "Hyderabad"
            )
        }

        target = {

            90: forecast(
                90,
                "Hyderabad"
            )
        }

        inserts, mapping = plan_forecasts(

            source,

            target
        )

        self.assertEqual(
            inserts,
            []
        )

        self.assertEqual(
            mapping[85],
            90
        )


    def test_same_key_different_payload(self):

        source = {

            85: forecast(

                85,

                "Delhi",

                '{"aqi":100}'
            )
        }

        target = {

            90: forecast(

                90,

                "Delhi",

                '{"aqi":150}'
            )
        }

        with self.assertRaises(RuntimeError):

            plan_forecasts(

                source,

                target
            )


    def test_monitoring_reference_remap(self):

        source = {

            139: monitoring(
                139,
                85
            )
        }

        result = plan_monitoring_logs(

            source,

            {},

            {85: 94}
        )

        self.assertEqual(
            len(result),
            1
        )

        self.assertEqual(
            result[0]["forecast_id"],
            94
        )

        self.assertEqual(
            source[139]["forecast_id"],
            85
        )


    def test_missing_forecast_reference(self):

        source = {

            139: monitoring(
                139,
                85
            )
        }

        with self.assertRaises(RuntimeError):

            plan_monitoring_logs(

                source,

                {},

                {}
            )


    def test_monitoring_duplicate_multiplicity(self):

        source = {

            139: monitoring(139, 85),

            140: monitoring(140, 85)
        }

        target = {

            150: monitoring(150, 94)
        }

        inserts = plan_monitoring_logs(

            source,

            target,

            {85: 94}
        )

        self.assertEqual(
            len(inserts),
            1
        )

        self.assertEqual(
            inserts[0]["forecast_id"],
            94
        )


    def test_complete_plan_idempotency(self):

        source = {

            "predictions": {

                1: {
                    "id": 1,
                    "aqi": 100
                }
            },

            "temporal_forecasts": {

                85: forecast(
                    85,
                    "Hyderabad"
                )
            },

            "monitoring_logs": {

                139: monitoring(
                    139,
                    85
                )
            }
        }

        target = {

            "predictions": {

                1: {
                    "id": 1,
                    "aqi": 100
                },

                2: {
                    "id": 2,
                    "aqi": 200
                }
            },

            "temporal_forecasts": {

                85: forecast(
                    85,
                    "Delhi"
                )
            },

            "monitoring_logs": {}
        }

        plan, mapping = build_plan(

            source,

            target
        )

        self.assertEqual(
            mapping[85],
            86
        )

        merged = {

            table: dict(records)

            for table, records in target.items()
        }

        for table, records in plan.items():

            for record in records:

                merged[table][
                    record["id"]
                ] = record

        second_plan, _ = build_plan(

            source,

            merged
        )

        self.assertEqual(

            sum(
                len(records)
                for records in second_plan.values()
            ),

            0
        )


if __name__ == "__main__":

    unittest.main(
        verbosity=2
    )