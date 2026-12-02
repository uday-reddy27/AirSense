"""Safely reconcile local AirSense records with Neon PostgreSQL."""

import argparse
import getpass
import sys

import psycopg

from psycopg import sql

from .container_runtime import read_secret
from .cloud_database import normalize_cloud_url


# ==================================================
# 1. CONFIGURATION
# ==================================================

TABLES = (
    "predictions",
    "temporal_forecasts",
    "monitoring_logs"
)

MAX_ROWS = 100000

DATABASE_NAME = "airsense_db"


# ==================================================
# 2. DATABASE CONNECTIONS
# ==================================================

def connect_local():

    return psycopg.connect(
        host="db",
        port=5432,
        dbname=DATABASE_NAME,
        user="airsense_user",
        password=read_secret("db_app_password"),
        connect_timeout=10,
        sslmode="disable",
        autocommit=True
    )


def connect_cloud(raw_url):

    url = normalize_cloud_url(raw_url)

    return psycopg.connect(
        host=url.host,
        port=url.port,
        dbname=url.database,
        user=url.username,
        password=url.password,
        autocommit=True,
        **dict(url.query)
    )


# ==================================================
# 3. DATABASE VALIDATION
# ==================================================

def validate_database(connection):

    name = connection.execute(
        "SELECT current_database()"
    ).fetchone()[0]

    if name != DATABASE_NAME:

        raise RuntimeError(
            "Unexpected database name"
        )


def table_identifier(table):

    return sql.Identifier(
        "public",
        table
    )


# ==================================================
# 4. READ TABLE STRUCTURE
# ==================================================

def get_columns(connection, table):

    columns = connection.execute(
        """
        SELECT
            column_name,
            udt_name,
            is_nullable,
            is_identity,
            is_generated
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = %s
        ORDER BY ordinal_position
        """,
        (table,)
    ).fetchall()

    if not columns:

        raise RuntimeError(
            f"Missing table: {table}"
        )

    if not any(
        column[0] == "id"
        and column[1] in {
            "int2",
            "int4",
            "int8"
        }
        for column in columns
    ):

        raise RuntimeError(
            f"Integer ID column missing: {table}"
        )

    if any(
        column[4] != "NEVER"
        for column in columns
    ):

        raise RuntimeError(
            f"Generated columns are unsupported: {table}"
        )

    return columns


# ==================================================
# 5. READ EXISTING RECORDS
# ==================================================

def read_records(connection, table, columns):

    fields = []

    names = [
        column[0]
        for column in columns
    ]

    for column in columns:

        name, data_type = column[:2]

        field = sql.Identifier(name)

        # Preserve the original JSON representation
        # and distinguish JSON null from SQL NULL.

        if data_type in {"json", "jsonb"}:

            field = sql.SQL(
                "{}::text"
            ).format(field)

        fields.append(field)

    statement = sql.SQL(
        """
        SELECT {}
        FROM {}
        ORDER BY id
        LIMIT %s
        """
    ).format(
        sql.SQL(", ").join(fields),
        table_identifier(table)
    )

    rows = connection.execute(
        statement,
        (MAX_ROWS + 1,)
    ).fetchall()

    if len(rows) > MAX_ROWS:

        raise RuntimeError(
            f"Safety row limit exceeded: {table}"
        )

    records = {}

    for row in rows:

        record = dict(
            zip(names, row)
        )

        record_id = record["id"]

        if (
            record_id is None
            or record_id in records
        ):

            raise RuntimeError(
                f"Invalid or duplicate ID: {table}"
            )

        records[record_id] = record

    return records


# ==================================================
# 6. BUILD RECONCILIATION PLAN
# ==================================================

def compare_records(source, target):

    source_ids = set(source)

    target_ids = set(target)

    shared_ids = source_ids & target_ids

    conflicts = sorted(
        record_id
        for record_id in shared_ids
        if source[record_id] != target[record_id]
    )

    missing_ids = sorted(
        source_ids - target_ids
    )

    target_only_ids = sorted(
        target_ids - source_ids
    )

    return {
        "local_count": len(source),
        "cloud_count": len(target),
        "matching_count": (
            len(shared_ids) - len(conflicts)
        ),
        "missing_ids": missing_ids,
        "conflicting_ids": conflicts,
        "cloud_only_ids": target_only_ids
    }


# ==================================================
# 7. CHECK FORECAST UNIQUE KEYS
# ==================================================

def forecast_key(record):

    return (
        record["city"],
        record["observed_at"],
        record["model_version"]
    )


def forecast_conflicts(source, target, missing_ids):

    target_keys = {
        forecast_key(record): record_id
        for record_id, record in target.items()
    }

    conflicts = []

    for record_id in missing_ids:

        key = forecast_key(
            source[record_id]
        )

        if key in target_keys:

            conflicts.append(
                (
                    record_id,
                    target_keys[key]
                )
            )

    return conflicts


# ==================================================
# 8. INSERT MISSING RECORDS
# ==================================================

def insert_records(
    connection,
    table,
    columns,
    records
):

    if not records:

        return 0

    names = [
        column[0]
        for column in columns
    ]

    placeholders = []

    for column in columns:

        data_type = column[1]

        if data_type == "json":

            placeholders.append(
                sql.SQL("%s::json")
            )

        elif data_type == "jsonb":

            placeholders.append(
                sql.SQL("%s::jsonb")
            )

        else:

            placeholders.append(
                sql.Placeholder()
            )

    override = (
        sql.SQL("OVERRIDING SYSTEM VALUE")
        if any(
            column[3] == "YES"
            for column in columns
        )
        else sql.SQL("")
    )

    statement = sql.SQL(
        """
        INSERT INTO {} ({})
        {}
        VALUES ({})
        """
    ).format(
        table_identifier(table),

        sql.SQL(", ").join(
            sql.Identifier(name)
            for name in names
        ),

        override,

        sql.SQL(", ").join(
            placeholders
        )
    )

    values = [
        tuple(
            record[name]
            for name in names
        )
        for record in records
    ]

    with connection.cursor() as cursor:

        cursor.executemany(
            statement,
            values
        )

    return len(records)


# ==================================================
# 9. REPAIR AUTO-INCREMENT SEQUENCES
# ==================================================

def repair_sequence(connection, table):

    sequence = connection.execute(
        """
        SELECT pg_get_serial_sequence(%s, 'id')
        """,
        (f"public.{table}",)
    ).fetchone()[0]

    if sequence is None:

        raise RuntimeError(
            f"Sequence missing: {table}"
        )

    details = connection.execute(
        """
        SELECT
            n.nspname,
            c.relname,
            s.seqincrement,
            s.seqcache,
            s.seqmax,
            s.seqcycle
        FROM pg_class c
        JOIN pg_namespace n
            ON n.oid = c.relnamespace
        JOIN pg_sequence s
            ON s.seqrelid = c.oid
        WHERE c.oid = %s::regclass
        """,
        (sequence,)
    ).fetchone()

    if details is None:

        raise RuntimeError(
            f"Invalid sequence: {table}"
        )

    (
        schema_name,
        sequence_name,
        increment,
        cache,
        maximum,
        cycles
    ) = details

    if increment != 1 or cache != 1 or cycles:

        raise RuntimeError(
            f"Unsupported sequence configuration: {table}"
        )

    identifier = sql.Identifier(
        schema_name,
        sequence_name
    )

    last_value, is_called = connection.execute(
        sql.SQL(
            "SELECT last_value, is_called FROM {}"
        ).format(identifier)
    ).fetchone()

    max_id = connection.execute(
        sql.SQL(
            "SELECT COALESCE(MAX(id), 0) FROM {}"
        ).format(
            table_identifier(table)
        )
    ).fetchone()[0]

    current_next = (
        last_value + 1
        if is_called
        else last_value
    )

    required_next = max(
        current_next,
        max_id + 1
    )

    if required_next > maximum:

        raise RuntimeError(
            f"Sequence limit exceeded: {table}"
        )

    # Never move a sequence backwards.

    if required_next > current_next:

        connection.execute(
            sql.SQL(
                "ALTER SEQUENCE {} RESTART WITH {}"
            ).format(
                identifier,
                sql.Literal(required_next)
            )
        )

    print(
        f"{table}: next ID = {required_next}"
    )


# ==================================================
# 10. VERIFY FOREIGN KEY RELATIONSHIPS
# ==================================================

def verify_relationships(connection):

    orphan_count = connection.execute(
        """
        SELECT COUNT(*)
        FROM public.monitoring_logs m
        LEFT JOIN public.temporal_forecasts f
            ON f.id = m.forecast_id
        WHERE m.forecast_id IS NOT NULL
          AND f.id IS NULL
        """
    ).fetchone()[0]

    if orphan_count:

        raise RuntimeError(
            "Orphaned monitoring records detected"
        )

    print(
        "Monitoring-to-forecast relationships: OK"
    )


# ==================================================
# 11. DATABASE RECONCILIATION
# ==================================================

def reconcile(local, cloud, apply=False):

    with local.transaction(), cloud.transaction():

        local.execute(
            """
            SET TRANSACTION
            ISOLATION LEVEL REPEATABLE READ,
            READ ONLY
            """
        )

        local.execute(
            "SET LOCAL TIME ZONE 'UTC'"
        )

        if apply:

            cloud.execute(
                """
                SET TRANSACTION
                ISOLATION LEVEL READ COMMITTED
                """
            )

        else:

            cloud.execute(
                """
                SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
                """
            )

        cloud.execute(
            "SET LOCAL TIME ZONE 'UTC'"
        )

        cloud.execute(
            "SET LOCAL lock_timeout = '5s'"
        )

        cloud.execute(
            "SET LOCAL statement_timeout = '60s'"
        )

        if apply:

            # Prevent concurrent writes while merging.

            cloud.execute(
                """
                LOCK TABLE
                    public.predictions,
                    public.temporal_forecasts,
                    public.monitoring_logs
                IN SHARE ROW EXCLUSIVE MODE
                """
            )

        validate_database(local)

        validate_database(cloud)

        plans = {}

        has_conflicts = False

        total_missing = 0

        print()
        print("=" * 60)
        print("AIRSENSE DATABASE RECONCILIATION")
        print("=" * 60)

        print(
            "Mode:",
            "APPLY" if apply else "READ-ONLY"
        )

        for table in TABLES:

            local_columns = get_columns(
                local,
                table
            )

            cloud_columns = get_columns(
                cloud,
                table
            )

            if local_columns != cloud_columns:

                raise RuntimeError(
                    f"Schema mismatch: {table}"
                )

            source = read_records(
                local,
                table,
                local_columns
            )

            target = read_records(
                cloud,
                table,
                cloud_columns
            )

            plan = compare_records(
                source,
                target
            )

            plans[table] = {
                "columns": cloud_columns,
                "source": source,
                "target": target,
                "plan": plan
            }

            missing = plan["missing_ids"]

            conflicts = plan["conflicting_ids"]

            total_missing += len(missing)

            if conflicts:

                has_conflicts = True

            print()
            print(f"Table: {table}")

            print(
                "Local records:",
                plan["local_count"]
            )

            print(
                "Cloud records:",
                plan["cloud_count"]
            )

            print(
                "Identical records:",
                plan["matching_count"]
            )

            print(
                "Missing cloud records:",
                len(missing)
            )

            print(
                "Cloud-only records:",
                len(plan["cloud_only_ids"])
            )

            print(
                "Conflicting records:",
                len(conflicts)
            )

            print(
                "Missing IDs:",
                missing[:100]
            )

            if conflicts:

                print(
                    "Conflicting IDs:",
                    conflicts[:100]
                )

            if table == "temporal_forecasts":

                key_conflicts = forecast_conflicts(
                    source,
                    target,
                    missing
                )

                if key_conflicts:

                    has_conflicts = True

                    print(
                        "Forecast unique-key conflicts:",
                        key_conflicts[:100]
                    )

        print()
        print(
            "Total missing records:",
            total_missing
        )

        print(
            "Worker heartbeat: preserved"
        )

        print(
            "Authentication tables: untouched"
        )

        if has_conflicts:

            raise RuntimeError(
                "Conflicts detected. "
                "Automatic reconciliation cancelled."
            )

        verify_relationships(cloud)

        if not apply:

            print()
            print(
                "Read-only preview completed."
            )

            print(
                "No database records were modified."
            )

            return

        # Insert parent forecasts before monitoring logs.

        total_inserted = 0

        for table in TABLES:

            item = plans[table]

            missing_records = [
                item["source"][record_id]
                for record_id in
                item["plan"]["missing_ids"]
            ]

            inserted = insert_records(
                cloud,
                table,
                item["columns"],
                missing_records
            )

            total_inserted += inserted

            print(
                f"{table}: inserted {inserted} records"
            )

            repair_sequence(
                cloud,
                table
            )

        # Verify all local and pre-existing cloud
        # records survived the merge.

        for table in TABLES:

            item = plans[table]

            actual = read_records(
                cloud,
                table,
                item["columns"]
            )

            expected = {
                **item["target"],
                **item["source"]
            }

            if actual != expected:

                raise RuntimeError(
                    f"Post-merge verification failed: {table}"
                )

        verify_relationships(cloud)

        print()
        print(
            "Records inserted:",
            total_inserted
        )

    if apply:

        print(
            "Transaction committed successfully."
        )

        print(
            "Database reconciliation completed."
        )


# ==================================================
# 12. COMMAND LINE ENTRY POINT
# ==================================================

def main():

    parser = argparse.ArgumentParser(
        description="AirSense database reconciliation"
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Insert missing records into Neon"
    )

    args = parser.parse_args()

    if not sys.stdin.isatty():

        print(
            "An interactive terminal is required.",
            file=sys.stderr
        )

        return 1

    if args.apply:

        print(
            "Apply mode will modify Neon PostgreSQL."
        )

        print(
            "Confirm that both databases are backed up "
            "and forecasting writers are stopped."
        )

        confirmation = input(
            "Type APPLY to continue: "
        )

        if confirmation != "APPLY":

            print("Cancelled.")

            return 1

    try:

        cloud_url = getpass.getpass(
            "Direct Neon connection URL: "
        )

        with connect_local() as local:

            with connect_cloud(cloud_url) as cloud:

                reconcile(
                    local,
                    cloud,
                    apply=args.apply
                )

        return 0

    except RuntimeError as exc:

        print(
            f"Reconciliation stopped: {exc}",
            file=sys.stderr
        )

        return 1

    except Exception as exc:

        print(
            "Reconciliation failed:",
            type(exc).__name__,
            file=sys.stderr
        )

        if getattr(exc, "sqlstate", None):

            print(
                "PostgreSQL SQLSTATE:",
                exc.sqlstate,
                file=sys.stderr
            )

        return 1


if __name__ == "__main__":

    raise SystemExit(main())