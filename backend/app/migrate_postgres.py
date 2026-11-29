
import argparse
import sqlite3

from contextlib import closing

from datetime import datetime, timezone

from pathlib import Path

from sqlalchemy import (
    create_engine,
    inspect,
    select,
    func,
    text
)

from sqlalchemy.engine import URL

from .run_postgres import configure_postgres


# ==================================================
# 1. MIGRATION CONFIGURATION
# ==================================================

TABLE_NAMES = (

    "predictions",

    "temporal_forecasts"
)

BATCH_SIZE = 500


# ==================================================
# 2. CREATE SAFE SQLITE BACKUP
# ==================================================

def backup_sqlite(source_path):

    source_path = Path(
        source_path
    ).resolve()

    if not source_path.is_file():

        raise FileNotFoundError(

            f"SQLite database not found: "
            f"{source_path}"
        )

    backup_dir = (

        source_path.parent / "backups"
    )

    backup_dir.mkdir(

        parents=True,

        exist_ok=True
    )

    timestamp = datetime.now(

        timezone.utc

    ).strftime("%Y%m%d_%H%M%S_%f")

    backup_path = backup_dir / (

        f"aqi_before_postgres_{timestamp}.db"
    )

    # Open the original database in read-only mode.

    source_uri = (

        source_path.as_uri() + "?mode=ro"
    )

    with closing(

        sqlite3.connect(
            source_uri,
            uri=True
        )

    ) as source:

        with closing(

            sqlite3.connect(
                str(backup_path)
            )

        ) as backup:

            source.backup(backup)

            integrity = backup.execute(

                "PRAGMA quick_check"

            ).fetchall()

            if integrity != [("ok",)]:

                raise RuntimeError(

                    "SQLite backup integrity check failed"
                )

    print(
        f"SQLite backup created: {backup_path}"
    )

    return backup_path


# ==================================================
# 3. NORMALIZE DATETIME VALUES
# ==================================================

def normalize_row(row):

    result = dict(row)

    for key, value in result.items():

        if isinstance(value, datetime):

            if value.tzinfo is None:

                value = value.replace(

                    tzinfo=timezone.utc
                )

            result[key] = value.astimezone(

                timezone.utc
            )

    return result


# ==================================================
# 4. COPY TABLE RECORDS
# ==================================================

def copy_table(

    source,

    destination,

    table
):

    source_count = source.execute(

        select(func.count())

        .select_from(table)

    ).scalar_one()

    print(

        f"\nMigrating table: {table.name}"
    )

    print(

        f"SQLite records: {source_count:,}"
    )

    result = source.execute(

        select(table).order_by(
            table.c.id
        )

    ).mappings()

    copied = 0

    for batch in result.partitions(

        BATCH_SIZE
    ):

        rows = [

            normalize_row(row)

            for row in batch
        ]

        if rows:

            destination.execute(

                table.insert(),

                rows
            )

            copied += len(rows)

    destination_count = destination.execute(

        select(func.count())

        .select_from(table)

    ).scalar_one()

    # Verify source and destination record counts.

    if (

        copied != source_count

        or destination_count != source_count

    ):

        raise RuntimeError(

            f"Record count mismatch: {table.name}"
        )

    print(

        f"PostgreSQL records: "
        f"{destination_count:,}"
    )

    # Verify complete data values, including
    # JSON payloads and original primary keys.

    source_rows = source.execute(

        select(table).order_by(table.c.id)

    ).mappings().all()

    destination_rows = destination.execute(

        select(table).order_by(table.c.id)

    ).mappings().all()

    normalized_source = [

        normalize_row(row)

        for row in source_rows
    ]

    normalized_destination = [

        normalize_row(row)

        for row in destination_rows
    ]

    if normalized_source != normalized_destination:

        raise RuntimeError(

            f"Data verification failed: "
            f"{table.name}"
        )

    print(

        f"Full data verification: PASSED"
    )

    return source_count


# ==================================================
# 5. RESET POSTGRESQL PRIMARY KEY SEQUENCE
# ==================================================

def reset_sequence(connection, table):

    max_id = connection.execute(

        select(
            func.max(table.c.id)
        )

    ).scalar_one()

    sequence = connection.execute(

        text(

            "SELECT pg_get_serial_sequence("
            ":table_name, 'id')"
        ),

        {
            "table_name": table.name
        }

    ).scalar_one()

    if not sequence:

        raise RuntimeError(

            f"Primary key sequence not found: "
            f"{table.name}"
        )

    connection.execute(

        text(

            "SELECT setval("
            "CAST(:sequence AS regclass), "
            ":value, :called)"
        ),

        {

            "sequence": sequence,

            "value": (

                max_id

                if max_id is not None

                else 1
            ),

            "called": max_id is not None
        }
    )

    print(

        f"Primary key sequence reset: "
        f"{table.name}"
    )


# ==================================================
# 6. MAIN DATABASE MIGRATION
# ==================================================

def migrate(source_path):

    source_path = Path(
        source_path
    ).resolve()

    if not source_path.is_file():

        raise FileNotFoundError(

            f"SQLite source does not exist: "
            f"{source_path}"
        )

    # Set PostgreSQL environment configuration
    # before importing the application's engine.

    configure_postgres()

    from . import database as db

    # Import the temporal model definition
    # so it is registered with the same Base.

    from .forecast_store import TemporalRecord

    if db.engine.dialect.name != "postgresql":

        raise RuntimeError(

            "Destination must be PostgreSQL"
        )

    tables = [

        db.Prediction.__table__,

        TemporalRecord.__table__
    ]

    backup_path = backup_sqlite(source_path)

    source_engine = create_engine(

        URL.create(

            "sqlite",

            database=str(backup_path)
        ),

        hide_parameters=True
    )

    counts = {}

    try:

        with source_engine.connect() as source:

            available_tables = set(

                inspect(source).get_table_names()
            )

            missing = (

                set(TABLE_NAMES)

                - available_tables
            )

            if missing:

                raise RuntimeError(

                    "Source database is missing "
                    f"tables: {sorted(missing)}"
                )

            # Create destination tables and migrate
            # both datasets inside one transaction.

            with db.engine.begin() as destination:

                identity = destination.execute(

                    text(

                        "SELECT current_database(), "
                        "current_user"
                    )

                ).one()

                print(

                    f"\nConnected to PostgreSQL: "
                    f"{identity[0]}"
                )

                print(

                    f"Database user: {identity[1]}"
                )

                db.Base.metadata.create_all(

                    bind=destination
                )

                # Never overwrite existing
                # PostgreSQL records.

                for table in tables:

                    existing_count = (

                        destination.execute(

                            select(func.count())

                            .select_from(table)

                        ).scalar_one()
                    )

                    if existing_count > 0:

                        raise RuntimeError(

                            f"Destination table "
                            f"{table.name} already "
                            f"contains records. "

                            "Migration stopped to "
                            "prevent data duplication "
                            "or data loss."
                        )

                # Transfer both tables.

                for table in tables:

                    counts[table.name] = (

                        copy_table(

                            source,

                            destination,

                            table
                        )
                    )

                # Align automatic IDs with the
                # original imported record IDs.

                for table in tables:

                    reset_sequence(

                        destination,

                        table
                    )

        # Reaching this point means the migration
        # transaction has committed successfully.

        print("\n" + "=" * 60)

        print("POSTGRESQL MIGRATION SUCCESSFUL")

        print("=" * 60)

        for name, count in counts.items():

            print(

                f"{name}: {count:,} records migrated"
            )

        print(

            f"Total migrated: "
            f"{sum(counts.values()):,}"
        )

        print("Original SQLite database preserved.")

        print(f"Backup location: {backup_path}")

        print("=" * 60)

    finally:

        source_engine.dispose()

        db.engine.dispose()


# ==================================================
# 7. COMMAND LINE EXECUTION
# ==================================================

def main():

    parser = argparse.ArgumentParser(

        description=(

            "Migrate AirSense SQLite "
            "database to PostgreSQL"
        )
    )

    parser.add_argument(

        "--sqlite",

        type=Path,

        default=Path("aqi.db"),

        help="Path to the existing SQLite database"
    )

    args = parser.parse_args()

    print("=" * 60)

    print("AIRSENSE DATABASE MIGRATION")

    print("=" * 60)

    try:

        migrate(args.sqlite)

    except Exception as error:

        print("\nMigration failed.")

        print(

            "Error type:",
            type(error).__name__
        )

        if isinstance(

            error,

            (RuntimeError, FileNotFoundError)
        ):

            print(str(error))

        else:

            print(

                "Check PostgreSQL connectivity, "
                "permissions and database schema."
            )

        print(

            "The original SQLite database "
            "has not been modified."
        )

        raise SystemExit(1) from None


if __name__ == "__main__":

    main()