"""
AirSense Phase 13.10.1
Least-privilege PostgreSQL runtime verification.

Validates:
- Database identity
- Restricted role attributes
- Database and schema permissions
- Table ownership
- Table privileges
- Sequence privileges
- Client-side TLS encryption

All database checks are read-only.
"""

import getpass
import os
import sys

from sqlalchemy import text
from sqlalchemy.engine import make_url


VERSION = "13.10.1"

EXPECTED_DATABASE = "airsense_db"

EXPECTED_ROLE = "airsense_runtime"

EXPECTED_HOST = (
    "ep-sparkling-heart-bimsmd2a."
    "c-5.ap-southeast-1.aws.neon.tech"
)


# ==================================================
# 1. EXPECTED DATABASE PERMISSIONS
# ==================================================

TABLE_PERMISSIONS = {
    "predictions": {
        "SELECT",
        "INSERT",
        "UPDATE",
    },

    "temporal_forecasts": {
        "SELECT",
        "INSERT",
        "UPDATE",
    },

    "monitoring_logs": {
        "SELECT",
        "INSERT",
    },

    "worker_heartbeat": {
        "SELECT",
        "INSERT",
        "UPDATE",
    },

    "scheduled_monitoring_runs": {
        "SELECT",
        "INSERT",
    },

    "auth_sessions": {
        "SELECT",
        "INSERT",
        "UPDATE",
        "DELETE",
    },

    "auth_rate_limits": {
        "SELECT",
        "INSERT",
        "UPDATE",
        "DELETE",
    },
}


ALL_TABLE_PRIVILEGES = (
    "SELECT",
    "INSERT",
    "UPDATE",
    "DELETE",
    "TRUNCATE",
    "REFERENCES",
    "TRIGGER",
    "MAINTAIN",
)


SEQUENCE_TABLES = (
    "predictions",
    "temporal_forecasts",
    "monitoring_logs",
    "worker_heartbeat",
)


class VerificationError(RuntimeError):
    """Safe verification failure."""


def require(condition, message):
    if not condition:
        raise VerificationError(message)


# ==================================================
# 2. DATABASE IDENTITY
# ==================================================

def verify_identity(connection):

    result = connection.execute(
        text(
            """
            SELECT
                current_database() AS database_name,
                current_user AS username,
                session_user AS login_username
            """
        )
    ).mappings().one()

    require(
        result["database_name"] == EXPECTED_DATABASE,
        "Unexpected database name."
    )

    require(
        result["username"] == EXPECTED_ROLE,
        "Unexpected database role."
    )

    require(
        result["login_username"] == EXPECTED_ROLE,
        "Unexpected session role."
    )

    print("PASS 01: Database and runtime identity")


# ==================================================
# 3. ROLE ATTRIBUTES
# ==================================================

def verify_role_attributes(connection):

    role = connection.execute(
        text(
            """
            SELECT
                rolsuper,
                rolcreatedb,
                rolcreaterole,
                rolreplication,
                rolbypassrls,
                rolcanlogin
            FROM pg_roles
            WHERE rolname = current_user
            """
        )
    ).mappings().one()

    restricted_attributes = (
        "rolsuper",
        "rolcreatedb",
        "rolcreaterole",
        "rolreplication",
        "rolbypassrls",
    )

    for attribute in restricted_attributes:

        require(
            not role[attribute],
            f"Unsafe role attribute: {attribute}"
        )

    require(
        role["rolcanlogin"],
        "Runtime login is disabled."
    )

    administrative_roles = (
        "neon_superuser",
        "airsense_db_owner",
        "pg_read_all_data",
        "pg_write_all_data",
    )

    for role_name in administrative_roles:

        membership = connection.execute(
            text(
                """
                SELECT pg_has_role(
                    current_user,
                    oid,
                    'MEMBER'
                )
                FROM pg_roles
                WHERE rolname = :role_name
                """
            ),
            {"role_name": role_name}
        ).scalar_one_or_none()

        require(
            not membership,
            f"Unexpected role membership: {role_name}"
        )

    print("PASS 02: Restricted role attributes")


# ==================================================
# 4. DATABASE AND SCHEMA PERMISSIONS
# ==================================================

def verify_database_permissions(connection):

    permissions = connection.execute(
        text(
            """
            SELECT
                has_database_privilege(
                    current_user,
                    current_database(),
                    'CONNECT'
                ) AS can_connect,

                has_database_privilege(
                    current_user,
                    current_database(),
                    'CREATE'
                ) AS can_create_schema,

                has_schema_privilege(
                    current_user,
                    'public',
                    'USAGE'
                ) AS can_use_schema,

                has_schema_privilege(
                    current_user,
                    'public',
                    'CREATE'
                ) AS can_create_table
            """
        )
    ).mappings().one()

    require(
        permissions["can_connect"],
        "Database CONNECT permission missing."
    )

    require(
        permissions["can_use_schema"],
        "Public schema USAGE permission missing."
    )

    require(
        not permissions["can_create_schema"],
        "Runtime role can create schemas."
    )

    require(
        not permissions["can_create_table"],
        "Runtime role can create permanent tables."
    )

    print(
        "PASS 03: Restricted database "
        "and schema permissions"
    )


# ==================================================
# 5. TABLE OWNERSHIP
# ==================================================

def verify_table_ownership(connection):

    owned_tables = connection.execute(
        text(
            """
            SELECT tablename
            FROM pg_catalog.pg_tables
            WHERE schemaname = 'public'
              AND tableowner = current_user
            """
        )
    ).scalars().all()

    require(
        not owned_tables,
        "Runtime role owns application tables."
    )

    print("PASS 04: No application table ownership")


# ==================================================
# 6. TABLE PRIVILEGES
# ==================================================

def verify_table_permissions(connection):

    permissions = dict(TABLE_PERMISSIONS)
    if os.getenv("AIRSENSE_PROVIDER_CACHE", "memory").strip().lower() == "postgres":
        permissions.update({"provider_cache": {"SELECT", "INSERT", "UPDATE"},
                            "provider_budget": {"SELECT", "UPDATE"}})

    if os.getenv("AIRSENSE_VERIFY_ENVIRONMENT_STORAGE", "off").strip().lower() == "on":
        permissions.update({"environment_provider_cache": {"SELECT", "INSERT", "UPDATE"},
                            "environment_provider_budget": {"SELECT", "UPDATE"}})

    for table_name, expected in permissions.items():

        qualified_name = f"public.{table_name}"

        for privilege in ALL_TABLE_PRIVILEGES:

            actual = connection.execute(
                text(
                    """
                    SELECT has_table_privilege(
                        current_user,
                        :table_name,
                        :privilege
                    )
                    """
                ),
                {
                    "table_name": qualified_name,
                    "privilege": privilege,
                }
            ).scalar_one()

            expected_value = privilege in expected

            require(
                bool(actual) == expected_value,
                (
                    f"Unexpected privilege: "
                    f"{table_name} / {privilege}; "
                    f"expected={expected_value}, "
                    f"actual={bool(actual)}"
                )
            )

            grantable = connection.execute(
                text(
                    """
                    SELECT has_table_privilege(
                        current_user,
                        :table_name,
                        :privilege
                    )
                    """
                ),
                {
                    "table_name": qualified_name,
                    "privilege": (
                        privilege + " WITH GRANT OPTION"
                    ),
                }
            ).scalar_one()

            require(
                not grantable,
                (
                    f"Unexpected grant option: "
                    f"{table_name} / {privilege}"
                )
            )

        # Validate table read access without
        # displaying any application records.

        connection.execute(
            text(
                f"SELECT 1 FROM {qualified_name} LIMIT 0"
            )
        )

        print(f"  Verified table: {table_name}")

    print("PASS 05: Exact application table permissions")


# ==================================================
# 7. SEQUENCE PRIVILEGES
# ==================================================

def verify_sequences(connection):

    for table_name in SEQUENCE_TABLES:

        sequence = connection.execute(
            text(
                """
                SELECT pg_get_serial_sequence(
                    :table_name,
                    'id'
                )
                """
            ),
            {
                "table_name": f"public.{table_name}"
            }
        ).scalar_one()

        if sequence is None:

            print(
                f"  No ID sequence required: {table_name}"
            )

            continue

        for privilege in ("USAGE", "SELECT", "UPDATE"):

            actual = connection.execute(
                text(
                    """
                    SELECT has_sequence_privilege(
                        current_user,
                        :sequence_name,
                        :privilege
                    )
                    """
                ),
                {
                    "sequence_name": sequence,
                    "privilege": privilege,
                }
            ).scalar_one()

            require(
                bool(actual) == (privilege == "USAGE"),
                (
                    f"Unexpected sequence privilege: "
                    f"{table_name} / {privilege}"
                )
            )

            grantable = connection.execute(
                text(
                    """
                    SELECT has_sequence_privilege(
                        current_user,
                        :sequence_name,
                        :privilege
                    )
                    """
                ),
                {
                    "sequence_name": sequence,
                    "privilege": (
                        privilege + " WITH GRANT OPTION"
                    ),
                }
            ).scalar_one()

            require(
                not grantable,
                (
                    f"Unexpected sequence grant option: "
                    f"{table_name}"
                )
            )

        print(
            f"  Verified sequence: {sequence}"
        )

    print("PASS 06: Restricted sequence permissions")


# ==================================================
# 8. CLIENT-SIDE TLS VERIFICATION
# ==================================================

def verify_tls(connection):

    driver_connection = (
        connection.connection.driver_connection
    )

    parameters = (
        driver_connection.info.get_parameters()
    )

    require(
        driver_connection.pgconn.ssl_in_use,
        "PostgreSQL client is not using TLS."
    )

    require(
        parameters.get("sslmode") == "verify-full",
        "Full certificate verification is required."
    )

    require(
        parameters.get("channel_binding") == "require",
        "Required channel binding is not configured."
    )

    require(
        parameters.get("host") == EXPECTED_HOST,
        "Unexpected PostgreSQL server hostname."
    )

    print("  Client-side TLS: enabled")
    print("  Certificate verification: verify-full")
    print("  Channel binding: required")
    print("  Neon hostname: verified")

    # Neon backend SSL statistics are informational.
    # They must not replace the client-side check.

    backend_ssl = connection.execute(
        text(
            """
            SELECT ssl, version
            FROM pg_stat_ssl
            WHERE pid = pg_backend_pid()
            """
        )
    ).mappings().one_or_none()

    if backend_ssl is not None:

        print(
            "  PostgreSQL backend SSL:",
            backend_ssl["ssl"]
        )

        if not backend_ssl["ssl"]:

            print(
                "  INFO: Backend SSL statistics "
                "may differ from client TLS "
                "when using the Neon proxy."
            )

    print("PASS 07: Verified client-side TLS connection")


# ==================================================
# 9. MAIN VERIFICATION
# ==================================================

def main():

    engine = None

    try:

        print("=" * 64)
        print("AIRSENSE RUNTIME ROLE VERIFICATION")
        print("Version:", VERSION)
        print("=" * 64)

        require(
            sys.stdin.isatty(),
            "An interactive terminal is required."
        )

        database_url = getpass.getpass(
            "Restricted Neon database URL: "
        ).strip()

        require(
            bool(database_url),
            "Database URL is required."
        )

        parsed = make_url(database_url)

        require(
            parsed.username == EXPECTED_ROLE,
            "Use the airsense_runtime database role."
        )

        require(
            parsed.database == EXPECTED_DATABASE,
            "Unexpected database name."
        )

        require(
            parsed.host == EXPECTED_HOST,
            "Use the existing direct Neon hostname."
        )

        require(
            parsed.port in (None, 5432),
            "Unexpected database port."
        )

        require(
            bool(parsed.password),
            "Database password is required."
        )

        require(
            parsed.query.get("sslmode") == "verify-full",
            "Database URL must use sslmode=verify-full."
        )

        require(
            parsed.query.get("channel_binding")
            == "require",
            "Database URL must require channel binding."
        )

        os.environ["DATABASE_URL"] = database_url

        os.environ["AIRSENSE_CLOUD_MODE"] = "on"

        # Use the existing AirSense database
        # configuration and TLS normalization.

        from . import database as db

        engine = db.engine

        os.environ.pop("DATABASE_URL", None)

        del database_url

        del parsed

        require(
            db.CLOUD_MODE,
            "Cloud database mode is not enabled."
        )

        require(
            db.DATABASE_BACKEND == "postgresql",
            "PostgreSQL backend is required."
        )

        with engine.begin() as connection:

            connection.execute(
                text("SET TRANSACTION READ ONLY")
            )

            connection.execute(
                text(
                    "SET LOCAL statement_timeout = '10s'"
                )
            )

            verify_identity(connection)

            verify_role_attributes(connection)

            verify_database_permissions(connection)

            verify_table_ownership(connection)

            verify_table_permissions(connection)

            verify_sequences(connection)

            verify_tls(connection)

        print()
        print("=" * 64)
        print(
            "All 7 runtime role verification "
            "checks passed."
        )
        print("No application data was modified.")
        print("=" * 64)

        return 0

    except VerificationError as exc:

        print(
            "VERIFICATION FAILED:",
            str(exc),
            file=sys.stderr
        )

        return 1

    except Exception as exc:

        # Do not expose raw database exception
        # messages that might contain credentials.

        print(
            "VERIFICATION FAILED:",
            type(exc).__name__,
            file=sys.stderr
        )

        print(
            "Check the connection configuration, "
            "database availability and installed driver.",
            file=sys.stderr
        )

        return 1

    finally:

        os.environ.pop("DATABASE_URL", None)

        if engine is not None:

            engine.dispose()


if __name__ == "__main__":

    raise SystemExit(main())