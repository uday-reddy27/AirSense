"""
AirSense Phase 13.10.1B

Regression tests for restricted PostgreSQL
runtime verification.

These tests use mocked database connections.

No live Neon connection is established.
No application data is modified.
No database credentials are required.
"""

import io
import unittest

from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import Mock

from app.verify_runtime_role import (
    EXPECTED_DATABASE,
    EXPECTED_ROLE,
    EXPECTED_HOST,
    VerificationError,
    verify_identity,
    verify_tls,
    verify_table_permissions,
)


# ==================================================
# 1. CLIENT TLS REGRESSION TESTS
# ==================================================

class RuntimeTLSVerificationTests(unittest.TestCase):

    def make_connection(
        self,
        client_ssl=True,
        backend_ssl=False,
        sslmode="verify-full",
        channel_binding="require",
        host=EXPECTED_HOST,
    ):

        parameters = {
            "sslmode": sslmode,
            "channel_binding": channel_binding,
            "host": host,
        }

        driver_connection = SimpleNamespace(

            pgconn=SimpleNamespace(
                ssl_in_use=client_ssl
            ),

            info=SimpleNamespace(
                get_parameters=lambda: parameters
            ),
        )

        connection = Mock()

        connection.connection = SimpleNamespace(
            driver_connection=driver_connection
        )

        backend_result = {
            "ssl": backend_ssl,
            "version": (
                "TLSv1.3" if backend_ssl else None
            ),
        }

        (
            connection.execute
            .return_value
            .mappings
            .return_value
            .one_or_none
            .return_value
        ) = backend_result

        return connection

    def test_verified_client_tls_with_neon_proxy(self):

        connection = self.make_connection(
            client_ssl=True,
            backend_ssl=False,
        )

        output = io.StringIO()

        with redirect_stdout(output):
            verify_tls(connection)

        self.assertIn(
            "PASS 07",
            output.getvalue()
        )

    def test_reject_unencrypted_client(self):

        connection = self.make_connection(
            client_ssl=False,
            backend_ssl=True,
        )

        with self.assertRaises(VerificationError):
            verify_tls(connection)

        connection.execute.assert_not_called()

    def test_reject_weak_sslmode(self):

        connection = self.make_connection(
            sslmode="require",
        )

        with self.assertRaises(VerificationError):
            verify_tls(connection)

    def test_reject_optional_channel_binding(self):

        connection = self.make_connection(
            channel_binding="prefer",
        )

        with self.assertRaises(VerificationError):
            verify_tls(connection)

    def test_reject_unexpected_hostname(self):

        connection = self.make_connection(
            host="unexpected.example.invalid",
        )

        with self.assertRaises(VerificationError):
            verify_tls(connection)


# ==================================================
# 2. DATABASE IDENTITY TESTS
# ==================================================

class RuntimeIdentityVerificationTests(
    unittest.TestCase
):

    def test_reject_database_owner(self):

        connection = Mock()

        (
            connection.execute
            .return_value
            .mappings
            .return_value
            .one
            .return_value
        ) = {
            "database_name": EXPECTED_DATABASE,
            "username": "airsense_db_owner",
            "login_username": "airsense_db_owner",
        }

        with self.assertRaises(VerificationError):
            verify_identity(connection)


# ==================================================
# 3. TABLE PRIVILEGE TESTS
# ==================================================

class RuntimePrivilegeVerificationTests(
    unittest.TestCase
):

    def test_reject_missing_required_privilege(self):

        connection = Mock()

        # The first required privilege is SELECT.
        connection.execute.return_value.scalar_one.return_value = (
            False
        )

        with self.assertRaises(VerificationError):
            verify_table_permissions(connection)

    def test_reject_unexpected_grant_option(self):

        connection = Mock()

        # SELECT is available, but WITH GRANT OPTION
        # must not be available to the runtime role.

        connection.execute.return_value.scalar_one.side_effect = [
            True,
            True,
        ]

        with self.assertRaises(VerificationError):
            verify_table_permissions(connection)


# ==================================================
# 4. TEST EXECUTION
# ==================================================

if __name__ == "__main__":

    unittest.main(verbosity=2)