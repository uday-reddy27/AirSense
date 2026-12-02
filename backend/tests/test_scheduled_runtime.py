import unittest

from types import SimpleNamespace

from unittest.mock import Mock

from starlette.responses import JSONResponse

from starlette.testclient import TestClient

from app.scheduled_runtime import (
    ScheduledApplication,
    valid_token,
    authenticated
)

from app.scheduled_monitor import (
    forecast_identity,
    validate_operation
)


TOKEN = "a" * 64

HEADERS = {

    "X-AirSense-Scheduler-Token": TOKEN
}

PATH = "/internal/scheduler/"


async def normal_application(
    scope,
    receive,
    send
):

    response = JSONResponse({

        "status": "normal_application"
    })

    await response(
        scope,
        receive,
        send
    )


class ScheduledRuntimeTests(unittest.TestCase):

    def setUp(self):

        self.runtime = SimpleNamespace(

            status="ready",

            start_once=Mock()
        )

        self.check = Mock(

            return_value={

                "status": "ready"
            }
        )

        self.execute = Mock(

            return_value={

                "status": "completed",

                "city": "Hyderabad",

                "outcome": "saved"
            }
        )

        self.app = ScheduledApplication(

            app=normal_application,

            runtime=self.runtime,

            enabled=True,

            token=TOKEN,

            check=self.check,

            execute=self.execute
        )

        self.client = TestClient(

            self.app,

            base_url="https://example.invalid"
        )

        self.addCleanup(
            self.client.close
        )


    def test_valid_token(self):

        self.assertTrue(
            valid_token(TOKEN)
        )

        self.assertFalse(
            valid_token("short-token")
        )


    def test_missing_authentication(self):

        result = self.client.post(
            PATH + "hyderabad"
        )

        self.assertEqual(
            result.status_code,
            401
        )

        self.execute.assert_not_called()


    def test_incorrect_authentication(self):

        result = self.client.post(

            PATH + "hyderabad",

            headers={

                "X-AirSense-Scheduler-Token":
                    "b" * 64
            }
        )

        self.assertEqual(
            result.status_code,
            401
        )

        self.execute.assert_not_called()


    def test_duplicate_auth_headers(self):

        headers = [

            (
                b"x-airsense-scheduler-token",
                TOKEN.encode()
            ),

            (
                b"x-airsense-scheduler-token",
                TOKEN.encode()
            )
        ]

        self.assertFalse(

            authenticated(
                headers,
                TOKEN
            )
        )


    def test_disabled_scheduler(self):

        self.app.enabled = False

        result = self.client.post(

            PATH + "hyderabad",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            404
        )

        self.execute.assert_not_called()


    def test_invalid_token_configuration(self):

        self.app.token = ""

        result = self.client.post(

            PATH + "hyderabad",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            503
        )

        self.execute.assert_not_called()


    def test_post_required(self):

        result = self.client.get(

            PATH + "hyderabad",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            405
        )


    def test_unknown_city(self):

        result = self.client.post(

            PATH + "unknown",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            404
        )


    def test_cold_start(self):

        self.runtime.status = "loading"

        result = self.client.post(

            PATH + "hyderabad",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            503
        )

        self.runtime.start_once.assert_called_once()

        self.execute.assert_not_called()


    def test_scheduler_preflight(self):

        result = self.client.post(

            PATH + "check",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            200
        )

        self.check.assert_called_once()

        self.execute.assert_not_called()


    def test_city_execution(self):

        result = self.client.post(

            PATH + "hyderabad",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            200
        )

        self.execute.assert_called_once_with(
            "hyderabad"
        )


    def test_duplicate_execution_response(self):

        self.execute.return_value = {

            "status": "already_completed"
        }

        result = self.client.post(

            PATH + "hyderabad",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            200
        )


    def test_busy_execution(self):

        self.execute.return_value = {

            "status": "busy"
        }

        result = self.client.post(

            PATH + "hyderabad",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            503
        )


    def test_safe_exception_response(self):

        self.execute.side_effect = RuntimeError(
            "private-credential"
        )

        result = self.client.post(

            PATH + "hyderabad",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            503
        )

        self.assertNotIn(

            "private-credential",

            result.text
        )


    def test_normal_application_forwarded(self):

        result = self.client.get(
            "/api/health"
        )

        self.assertEqual(

            result.json()["status"],

            "normal_application"
        )

        self.execute.assert_not_called()


    def test_query_parameters_rejected(self):

        result = self.client.post(

            PATH + "hyderabad?extra=value",

            headers=HEADERS
        )

        self.assertEqual(
            result.status_code,
            400
        )

        self.execute.assert_not_called()


class ForecastIdentityTests(unittest.TestCase):

    def test_forecast_id(self):

        result = forecast_identity({

            "forecast_id": 101,

            "reused": False
        })

        self.assertEqual(
            result["record_id"],
            101
        )

        self.assertEqual(
            result["outcome"],
            "saved"
        )


    def test_observation_identity(self):

        result = forecast_identity({

            "reused": True,

            "forecast": {

                "observed_at":
                    "2026-12-02T17:00:00+00:00"
            }
        })

        self.assertEqual(
            result["outcome"],
            "reused"
        )

        self.assertIsNotNone(
            result["observed_at"]
        )


    def test_ambiguous_identity(self):

        with self.assertRaises(RuntimeError):

            forecast_identity({

                "reused": False,

                "id": 10,

                "forecast_id": 20
            })


    def test_missing_identity(self):

        with self.assertRaises(RuntimeError):

            forecast_identity({

                "reused": True
            })


    def test_invalid_reuse_status(self):

        with self.assertRaises(RuntimeError):

            forecast_identity({

                "forecast_id": 101,

                "reused": "true"
            })


    def test_operation_signature(self):

        def operation(
            city,
            forecast_fn=None
        ):

            return city

        validate_operation(
            operation
        )


    def test_invalid_operation_signature(self):

        def operation(
            city,
            required_argument
        ):

            return city

        with self.assertRaises(TypeError):

            validate_operation(
                operation
            )


if __name__ == "__main__":

    unittest.main(
        verbosity=2
    )