"""Conflict-aware AirSense PostgreSQL reconciliation."""

import argparse
import getpass
import json
import sys

from collections import Counter
from decimal import Decimal

from .reconcile_cloud import (
    TABLES,
    connect_local,
    connect_cloud,
    validate_database,
    get_columns,
    read_records,
    insert_records,
    repair_sequence,
    verify_relationships,
    forecast_key
)


VERSION = "13.8.2.2"


# ==================================================
# 1. JSON PAYLOAD COMPARISON
# ==================================================

def reject_duplicate_keys(pairs):

    result = {}

    for key, value in pairs:

        if key in result:
            raise RuntimeError(
                "Duplicate JSON object key"
            )

        result[key] = value

    return result


def reject_constant(value):

    raise RuntimeError(
        "Unsupported JSON numeric constant"
    )


def canonical_value(value):

    if value is None:
        return ("null",)

    if isinstance(value, bool):
        return ("boolean", value)

    if isinstance(value, Decimal):
        return ("number", value)

    if isinstance(value, str):
        return ("string", value)

    if isinstance(value, list):

        return (
            "array",
            tuple(
                canonical_value(item)
                for item in value
            )
        )

    if isinstance(value, dict):

        return (
            "object",
            tuple(
                (
                    key,
                    canonical_value(item)
                )
                for key, item in sorted(
                    value.items()
                )
            )
        )

    raise RuntimeError(
        "Unsupported JSON payload type"
    )


def canonical_payload(payload):

    if payload is None:

        return ("sql-null",)

    value = json.loads(
        payload,
        parse_float=Decimal,
        parse_int=Decimal,
        parse_constant=reject_constant,
        object_pairs_hook=reject_duplicate_keys
    )

    return canonical_value(value)


def equivalent_forecasts(left, right):

    # Creation time is database-specific metadata.
    # All other fields, except ID, must match.

    ignored = {
        "id",
        "created_at",
        "payload"
    }

    left_fields = {

        key: value

        for key, value in left.items()

        if key not in ignored
    }

    right_fields = {

        key: value

        for key, value in right.items()

        if key not in ignored
    }

    return (

        left_fields == right_fields

        and canonical_payload(
            left["payload"]
        ) == canonical_payload(
            right["payload"]
        )
    )


# ==================================================
# 2. RECONCILE PREDICTIONS
# ==================================================

def plan_predictions(source, target):

    inserts = []

    for record_id, record in sorted(
        source.items()
    ):

        if record_id not in target:

            inserts.append(
                dict(record)
            )

        elif target[record_id] != record:

            raise RuntimeError(

                "Prediction ID conflict: "

                + str(record_id)
            )

    return inserts


# ==================================================
# 3. INDEX FORECAST BUSINESS KEYS
# ==================================================

def index_forecasts(records):

    index = {}

    for record_id, record in records.items():

        key = forecast_key(record)

        if any(
            value is None for value in key
        ):

            raise RuntimeError(
                "Null forecast business key"
            )

        if key in index:

            raise RuntimeError(
                "Duplicate forecast business key"
            )

        index[key] = record_id

    return index


# ==================================================
# 4. RECONCILE FORECASTS
# ==================================================

def plan_forecasts(source, target):

    index_forecasts(source)

    cloud_keys = index_forecasts(target)

    next_id = max(

        [0]

        + list(source)

        + list(target)

    ) + 1

    inserts = []

    id_mapping = {}

    for local_id, record in sorted(
        source.items()
    ):

        key = forecast_key(record)

        # Match forecasts by their business key,
        # not by database-specific numeric IDs.

        if key in cloud_keys:

            cloud_id = cloud_keys[key]

            cloud_record = target[cloud_id]

            if not equivalent_forecasts(
                record,
                cloud_record
            ):

                raise RuntimeError(

                    "Same forecast key but different "

                    "payload or record content; "

                    f"local ID={local_id}, "

                    f"cloud ID={cloud_id}, "

                    f"key={key!r}"
                )

            id_mapping[local_id] = cloud_id

            continue

        # Allocate a fresh ID above the existing
        # local and cloud IDs.

        cloud_id = next_id

        next_id += 1

        new_record = dict(record)

        new_record["id"] = cloud_id

        inserts.append(new_record)

        id_mapping[local_id] = cloud_id

    return inserts, id_mapping


# ==================================================
# 5. MONITORING LOG IDENTITY
# ==================================================

def monitoring_signature(record):

    # All fields except the numeric record ID
    # participate in the comparison.

    return tuple(

        sorted(

            (
                key,
                value
            )

            for key, value in record.items()

            if key != "id"
        )
    )


# ==================================================
# 6. RECONCILE MONITORING LOGS
# ==================================================

def plan_monitoring_logs(
    source,
    target,
    forecast_mapping
):

    available = Counter(

        monitoring_signature(record)

        for record in target.values()
    )

    next_id = max(

        [0]

        + list(source)

        + list(target)

    ) + 1

    inserts = []

    for local_id, record in sorted(
        source.items()
    ):

        mapped_record = dict(record)

        old_forecast_id = record[
            "forecast_id"
        ]

        if old_forecast_id is not None:

            if old_forecast_id not in forecast_mapping:

                raise RuntimeError(

                    "Unmapped monitoring forecast "

                    f"reference: {old_forecast_id}"
                )

            mapped_record["forecast_id"] = (

                forecast_mapping[
                    old_forecast_id
                ]
            )

        signature = monitoring_signature(
            mapped_record
        )

        # Preserve duplicate occurrences while
        # avoiding repeated imports on subsequent runs.

        if available[signature] > 0:

            available[signature] -= 1

            continue

        mapped_record["id"] = next_id

        next_id += 1

        inserts.append(mapped_record)

    return inserts


# ==================================================
# 7. CREATE COMPLETE MERGE PLAN
# ==================================================

def build_plan(source, target):

    prediction_inserts = plan_predictions(

        source["predictions"],

        target["predictions"]
    )

    forecast_inserts, mapping = plan_forecasts(

        source["temporal_forecasts"],

        target["temporal_forecasts"]
    )

    monitoring_inserts = plan_monitoring_logs(

        source["monitoring_logs"],

        target["monitoring_logs"],

        mapping
    )

    plan = {

        "predictions": prediction_inserts,

        "temporal_forecasts": forecast_inserts,

        "monitoring_logs": monitoring_inserts
    }

    return plan, mapping


# ==================================================
# 8. DISPLAY MERGE PLAN
# ==================================================

def print_plan(
    source,
    target,
    plan,
    mapping
):

    print()
    print("=" * 60)
    print("CONFLICT-AWARE RECONCILIATION PLAN")
    print("=" * 60)

    for table in TABLES:

        local_count = len(source[table])

        cloud_count = len(target[table])

        insert_count = len(plan[table])

        print()
        print(f"Table: {table}")

        print(
            "Local records:",
            local_count
        )

        print(
            "Cloud records:",
            cloud_count
        )

        print(
            "Records to insert:",
            insert_count
        )

        print(
            "Expected cloud total:",
            cloud_count + insert_count
        )

        print(
            "Existing cloud records overwritten: 0"
        )

    changed = {

        old_id: new_id

        for old_id, new_id in mapping.items()

        if old_id != new_id
    }

    print()
    print("Forecast ID mappings:")

    if not changed:

        print("  No changed IDs")

    else:

        for old_id, new_id in sorted(
            changed.items()
        ):

            print(
                f"  Local {old_id} -> Cloud {new_id}"
            )

    total = sum(
        len(records)
        for records in plan.values()
    )

    print()
    print(
        "Total records to insert:",
        total
    )

    print("Worker heartbeat: preserved")

    print("Authentication tables: untouched")


# ==================================================
# 9. TRANSACTIONAL RECONCILIATION
# ==================================================

def reconcile_v2(local, cloud, apply=False):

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

        local.execute(
            "SET LOCAL statement_timeout = '60s'"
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

        verify_relationships(local)

        verify_relationships(cloud)

        source = {}

        target = {}

        columns = {}

        # ------------------------------------------
        # Read all existing data
        # ------------------------------------------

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

            columns[table] = cloud_columns

            source[table] = read_records(

                local,

                table,

                local_columns
            )

            target[table] = read_records(

                cloud,

                table,

                cloud_columns
            )

        # ------------------------------------------
        # Generate merge plan
        # ------------------------------------------

        plan, mapping = build_plan(
            source,
            target
        )

        print_plan(
            source,
            target,
            plan,
            mapping
        )

        if not apply:

            print()
            print(
                "Read-only preview completed."
            )

            print(
                "No database records modified."
            )

            return

        # ------------------------------------------
        # Insert forecasts before associated logs
        # ------------------------------------------

        for table in TABLES:

            inserted = insert_records(

                cloud,

                table,

                columns[table],

                plan[table]
            )

            print(
                f"{table}: inserted {inserted}"
            )

            repair_sequence(
                cloud,
                table
            )

        # ------------------------------------------
        # Verify all existing cloud rows survived
        # ------------------------------------------

        actual = {}

        for table in TABLES:

            actual[table] = read_records(

                cloud,

                table,

                columns[table]
            )

            expected = dict(
                target[table]
            )

            for record in plan[table]:

                record_id = record["id"]

                if record_id in expected:

                    raise RuntimeError(
                        f"Unexpected ID collision: {table}"
                    )

                expected[record_id] = record

            if actual[table] != expected:

                raise RuntimeError(
                    f"Post-merge verification failed: {table}"
                )

        verify_relationships(cloud)

        # ------------------------------------------
        # Verify repeat execution creates no duplicates
        # ------------------------------------------

        second_plan, _ = build_plan(

            source,

            actual
        )

        remaining = sum(

            len(records)

            for records in second_plan.values()
        )

        if remaining != 0:

            raise RuntimeError(
                "Idempotency verification failed"
            )

        print()
        print(
            "Remaining records to import: 0"
        )

        print(
            "Foreign key verification: PASSED"
        )

        print(
            "Existing cloud data preservation: PASSED"
        )

        print(
            "Idempotency verification: PASSED"
        )

    print()
    print(
        "Transaction committed successfully."
    )

    print(
        "Conflict-aware reconciliation completed."
    )


# ==================================================
# 10. COMMAND LINE ENTRY POINT
# ==================================================

def main():

    parser = argparse.ArgumentParser(

        description=(
            "AirSense conflict-aware reconciliation"
        )
    )

    parser.add_argument(

        "--apply",

        action="store_true",

        help=(
            "Insert missing records with remapped IDs"
        )
    )

    args = parser.parse_args()

    if not sys.stdin.isatty():

        print(
            "Interactive terminal required.",
            file=sys.stderr
        )

        return 1

    print("=" * 60)

    print(
        "AirSense Reconciliation V2"
    )

    print(
        "Version:",
        VERSION
    )

    print(
        "Mode:",
        "APPLY" if args.apply else "READ-ONLY"
    )

    print("=" * 60)

    if args.apply:

        print(
            "Both database backups must be verified."
        )

        print(
            "Stop local and cloud forecasting writes."
        )

        confirmation = input(
            "Type MERGE to continue: "
        ).strip()

        if confirmation != "MERGE":

            print("Cancelled.")

            return 1

    try:

        cloud_url = getpass.getpass(
            "Direct Neon connection URL: "
        )

        with connect_local() as local:

            with connect_cloud(cloud_url) as cloud:

                reconcile_v2(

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