import os
import unittest

from unittest.mock import (
    Mock,
    patch
)

from app.cloud_monitor import (
    REQUIRED_TABLES,
    configure_environment,
    validate_tables,
    validate_model_bundle,
    execute_cycle
)


# ==================================================
# 1. CLOUD MONITORING TESTS
# ==================================================

class CloudMonitorTests(unittest.TestCase):

    def setUp(self):

        self.bundle = {

            "model": object(),

            "features": [

                f"feature_{i}"

                for i in range(75)
            ],

            "blend_weight": 1.0,

            "report": {

                "beats_persistence": True
            }
        }


    # ----------------------------------------------
    # Test 1: Cloud environment configuration
    # ----------------------------------------------

    def test_cloud_configuration(self):

        with patch.dict(

            os.environ,

            {

                "DATABASE_URL": "fake-test-url",

                "OPENWEATHER_API_KEY": "fake-test-key",

                "MODEL_PATH": "invalid-test-path",

                "DATA_MODE": "demo"
            },

            clear=True
        ):

            configure_environment()

            self.assertEqual(

                os.environ["AIRSENSE_CLOUD_MODE"],

                "on"
            )

            self.assertEqual(

                os.environ["DATA_MODE"],

                "live"
            )

            self.assertEqual(

                os.environ["AUTO_TRAIN_DEMO"],

                "false"
            )

            self.assertNotIn(

                "MODEL_PATH",

                os.environ
            )


    # ----------------------------------------------
    # Test 2: Reject missing database URL
    # ----------------------------------------------

    def test_missing_database_url(self):

        with patch.dict(

            os.environ,

            {

                "OPENWEATHER_API_KEY": "test"
            },

            clear=True
        ):

            with self.assertRaises(RuntimeError):

                configure_environment()


    # ----------------------------------------------
    # Test 3: Reject missing weather API key
    # ----------------------------------------------

    def test_missing_weather_key(self):

        with patch.dict(

            os.environ,

            {

                "DATABASE_URL": "test"
            },

            clear=True
        ):

            with self.assertRaises(RuntimeError):

                configure_environment()


    # ----------------------------------------------
    # Test 4: Validate complete database schema
    # ----------------------------------------------

    def test_complete_schema(self):

        validate_tables(
            REQUIRED_TABLES
        )


    # ----------------------------------------------
    # Test 5: Reject incomplete database schema
    # ----------------------------------------------

    def test_missing_schema(self):

        available = (

            REQUIRED_TABLES

            - {"auth_sessions"}
        )

        with self.assertRaises(RuntimeError):

            validate_tables(
                available
            )


    # ----------------------------------------------
    # Test 6: Validate trained model
    # ----------------------------------------------

    def test_valid_model(self):

        self.assertEqual(

            validate_model_bundle(
                self.bundle
            ),

            75
        )


    # ----------------------------------------------
    # Test 7: Reject incorrect feature count
    # ----------------------------------------------

    def test_invalid_features(self):

        self.bundle["features"] = [

            "pm25",

            "pm10"
        ]

        with self.assertRaises(RuntimeError):

            validate_model_bundle(
                self.bundle
            )


    # ----------------------------------------------
    # Test 8: Reject failed model benchmark
    # ----------------------------------------------

    def test_failed_persistence_benchmark(self):

        self.bundle["report"][
            "beats_persistence"
        ] = False

        with self.assertRaises(RuntimeError):

            validate_model_bundle(
                self.bundle
            )


    # ----------------------------------------------
    # Test 9: Reject incomplete model bundle
    # ----------------------------------------------

    def test_incomplete_model(self):

        del self.bundle["model"]

        with self.assertRaises(RuntimeError):

            validate_model_bundle(
                self.bundle
            )


    # ----------------------------------------------
    # Test 10: Execute worker in once mode
    # ----------------------------------------------

    def test_single_cycle(self):

        db = Mock()

        cycle = Mock()

        heartbeat = Mock()

        worker = Mock(
            return_value=0
        )

        store = Mock()

        store.cleanup.return_value = {

            "expired_sessions": 2,

            "expired_rate_limits": 5
        }

        result = execute_cycle(

            db,

            cycle,

            heartbeat,

            worker,

            store
        )

        worker.assert_called_once_with(

            db,

            cycle,

            heartbeat,

            True
        )

        store.cleanup.assert_called_once()

        self.assertEqual(

            result["exit_code"],

            0
        )

        self.assertEqual(

            result["cleanup"]["expired_sessions"],

            2
        )


    # ----------------------------------------------
    # Test 11: Failed worker prevents cleanup
    # ----------------------------------------------

    def test_worker_failure(self):

        worker = Mock(
            return_value=1
        )

        store = Mock()

        with self.assertRaises(RuntimeError):

            execute_cycle(

                Mock(),

                Mock(),

                Mock(),

                worker,

                store
            )

        store.cleanup.assert_not_called()


    # ----------------------------------------------
    # Test 12: Worker exception handling
    # ----------------------------------------------

    def test_worker_exception(self):

        worker = Mock(

            side_effect=RuntimeError(
                "Mock worker failure"
            )
        )

        store = Mock()

        with self.assertRaises(RuntimeError):

            execute_cycle(

                Mock(),

                Mock(),

                Mock(),

                worker,

                store
            )

        store.cleanup.assert_not_called()


    # ----------------------------------------------
    # Test 13: Unconfirmed worker result
    # ----------------------------------------------

    def test_unconfirmed_worker_result(self):

        worker = Mock(
            return_value=None
        )

        store = Mock()

        with self.assertRaises(RuntimeError):

            execute_cycle(

                Mock(),

                Mock(),

                Mock(),

                worker,

                store
            )

        store.cleanup.assert_not_called()


# ==================================================
# 2. TEST ENTRY POINT
# ==================================================

if __name__ == "__main__":

    unittest.main(
        verbosity=2
    )