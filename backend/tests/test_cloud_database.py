import os
import unittest

from unittest.mock import patch

from app.cloud_database import (
    CA_CERTIFICATE,
    cloud_mode_enabled,
    normalize_cloud_url,
    create_cloud_engine
)


# Fake credentials used only for configuration tests.
# These tests never connect to a real Neon database.

VALID_URL = (

    "postgresql://test_user:test_password"

    "@ep-example.ap-southeast-1.aws.neon.tech"

    "/airsense_db"

    "?sslmode=require&channel_binding=require"
)


class CloudDatabaseTests(unittest.TestCase):

    def test_cloud_mode_disabled(self):

        with patch.dict(

            os.environ,

            {"AIRSENSE_CLOUD_MODE": "off"}
        ):

            self.assertFalse(
                cloud_mode_enabled()
            )


    def test_cloud_mode_enabled(self):

        with patch.dict(

            os.environ,

            {"AIRSENSE_CLOUD_MODE": "on"}
        ):

            self.assertTrue(
                cloud_mode_enabled()
            )


    def test_missing_database_url(self):

        with self.assertRaises(RuntimeError):

            normalize_cloud_url("")


    def test_sqlite_rejected(self):

        with self.assertRaises(RuntimeError):

            normalize_cloud_url(
                "sqlite:///./aqi.db"
            )


    def test_invalid_url(self):

        with self.assertRaises(RuntimeError):

            normalize_cloud_url(
                "invalid-url"
            )


    def test_pooled_connection_rejected(self):

        url = VALID_URL.replace(

            "ep-example.",

            "ep-example-pooler."
        )

        with self.assertRaises(RuntimeError):

            normalize_cloud_url(url)


    def test_wrong_database_rejected(self):

        url = VALID_URL.replace(

            "/airsense_db",

            "/another_database"
        )

        with self.assertRaises(RuntimeError):

            normalize_cloud_url(url)


    def test_missing_password_rejected(self):

        url = VALID_URL.replace(

            ":test_password@",

            "@"
        )

        with self.assertRaises(RuntimeError):

            normalize_cloud_url(url)


    def test_non_neon_host_rejected(self):

        url = VALID_URL.replace(

            "ep-example.ap-southeast-1.aws.neon.tech",

            "localhost"
        )

        with self.assertRaises(RuntimeError):

            normalize_cloud_url(url)


    def test_secure_url_normalization(self):

        url = normalize_cloud_url(VALID_URL)

        self.assertEqual(

            url.drivername,

            "postgresql+psycopg"
        )

        self.assertEqual(

            url.query["sslmode"],

            "verify-full"
        )

        self.assertEqual(

            url.query["sslrootcert"],

            CA_CERTIFICATE
        )

        self.assertEqual(

            url.query["channel_binding"],

            "require"
        )

        self.assertEqual(

            url.query["gssencmode"],

            "disable"
        )


    def test_weak_ssl_mode_overridden(self):

        raw_url = VALID_URL.replace(

            "sslmode=require",

            "sslmode=disable"
        )

        url = normalize_cloud_url(raw_url)

        self.assertEqual(

            url.query["sslmode"],

            "verify-full"
        )


    def test_unexpected_parameters_rejected(self):

        raw_url = VALID_URL + "&host=localhost"

        with self.assertRaises(RuntimeError):

            normalize_cloud_url(raw_url)


    @patch("app.cloud_database.Path")
    def test_missing_certificate_rejected(

        self,

        mock_path
    ):

        mock_path.return_value.is_file.return_value = False

        with self.assertRaises(RuntimeError):

            create_cloud_engine(VALID_URL)


    @patch("app.cloud_database.create_engine")
    @patch("app.cloud_database.Path")
    def test_cloud_engine_configuration(

        self,

        mock_path,

        mock_create_engine
    ):

        certificate = mock_path.return_value

        certificate.is_file.return_value = True

        certificate.stat.return_value.st_size = 100

        create_cloud_engine(VALID_URL)

        options = (
            mock_create_engine.call_args.kwargs
        )

        self.assertEqual(

            options["pool_size"],

            2
        )

        self.assertEqual(

            options["max_overflow"],

            1
        )

        self.assertEqual(

            options["pool_timeout"],

            5
        )

        self.assertTrue(

            options["pool_pre_ping"]
        )

        self.assertTrue(

            options["hide_parameters"]
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)