
import csv
import io
import json
import math

from collections import defaultdict, Counter

from datetime import (
    date,
    datetime,
    time,
    timedelta,
    timezone
)

from statistics import mean

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query
)

from fastapi.responses import Response

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from . import database as db

from .forecast_store import (
    TemporalRecord,
    model_version
)

from .monitoring import MonitoringLog
from .model import CITIES

from .temporal import (
    MODEL_FILE,
    resolve_city
)


# ==================================================
# 1. ANALYTICS CONFIGURATION
# ==================================================

router = APIRouter(
    prefix="/api/analytics",
    tags=["Analytics"]
)

POLLUTANTS = (
    "pm25",
    "pm10",
    "no2",
    "so2",
    "co",
    "o3"
)

EXPLANATION = MODEL_FILE.with_name(
    "aqi_temporal_shap.json"
)


# ==================================================
# 2. DATA VALIDATION
# ==================================================

def utc(value):

    if isinstance(value, str):

        value = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

    if value.tzinfo is None:

        return value.replace(
            tzinfo=timezone.utc
        )

    return value.astimezone(
        timezone.utc
    )


def number(value, maximum=None):

    if isinstance(value, bool):

        return None

    if not isinstance(value, (int, float)):

        return None

    if not math.isfinite(value) or value < 0:

        return None

    if maximum is not None and value > maximum:

        return None

    return float(value)


# ==================================================
# 3. VALIDATE ANALYTICS FILTERS
# ==================================================

def filters(

    start: date,

    end: date,

    city: str = Query(
        "all",
        max_length=100
    ),

    version: str = Query(
        "current",
        pattern=r"^(current|[a-f0-9]{64})$"
    )

):

    if end < start or (end - start).days >= 90:

        raise HTTPException(
            422,
            "Select an inclusive range of 1 to 90 days."
        )

    if end > datetime.now(timezone.utc).date():

        raise HTTPException(
            422,
            "End date cannot be in the future (UTC)."
        )

    if city.casefold() != "all":

        city = resolve_city(city)

    else:

        city = None

    if version == "current":

        version = model_version()

    return (

        datetime.combine(
            start,
            time.min,
            timezone.utc
        ),

        datetime.combine(
            end + timedelta(days=1),
            time.min,
            timezone.utc
        ),

        city,

        version
    )


# ==================================================
# 4. RETRIEVE STORED FORECASTS
# ==================================================

def read_records(
    session,
    start,
    stop,
    city,
    version
):

    query = select(TemporalRecord).where(

        TemporalRecord.observed_at
        >= start.isoformat(),

        TemporalRecord.observed_at
        < stop.isoformat(),

        TemporalRecord.model_version
        == version
    )

    if city:

        query = query.where(
            TemporalRecord.city == city
        )

    return session.scalars(

        query.order_by(

            TemporalRecord.observed_at,

            TemporalRecord.id
        )

    ).all()


# ==================================================
# 5. EXTRACT VALID FORECAST RECORDS
# ==================================================

def extract(row):

    p = row.payload

    try:

        observed = utc(row.observed_at)

        target = utc(p["target_at"])

        issued = utc(row.created_at)

    except (
        TypeError,
        ValueError,
        KeyError,
        AttributeError
    ):

        return None

    current = number(
        p.get("current_aqi"),
        500
    )

    predicted = number(
        p.get("predicted_aqi"),
        500
    )

    if (
        current is None
        or predicted is None
        or target - observed != timedelta(hours=24)
    ):

        return None

    if issued < observed:

        return None

    measurements = p.get("measurements") or {}

    return {

        "id": row.id,

        "city": row.city,

        "observed_at": observed,

        "target_at": target,

        "created_at": issued,

        "model_version": row.model_version,

        "current": current,

        "predicted": predicted,

        "category": p.get("category", ""),

        **{

            key: number(measurements.get(key))

            for key in POLLUTANTS
        }
    }


# ==================================================
# 6. MATCH FORECASTS WITH LATER AQI PROXIES
# ==================================================

def analyze_records(
    records,
    start,
    stop,
    now
):

    valid = [

        item

        for row in records

        if (item := extract(row)) is not None
    ]

    later = {}

    # Build an exact city, timestamp and
    # model-version lookup.

    for item in valid:

        if item["created_at"] <= now:

            key = (

                item["city"],

                item["observed_at"],

                item["model_version"]
            )

            later.setdefault(key, item)

    selected = []

    for item in valid:

        if not start <= item["observed_at"] < stop:

            continue

        item = dict(item)

        item["outcome"] = None

        target = item["target_at"]

        match = later.get((

            item["city"],

            target,

            item["model_version"]
        ))

        # Exclude forecasts issued at or
        # after the forecast target.

        if (

            item["created_at"] > now

            or item["created_at"] >= target
        ):

            item["evaluation_status"] = (
                "invalid_issue_time"
            )

        elif target > now:

            item["evaluation_status"] = "pending"

        elif match is None:

            item["evaluation_status"] = (
                "missing_outcome"
            )

        else:

            item["evaluation_status"] = "matched"

            item["outcome"] = match["current"]

        selected.append(item)

    return selected


# ==================================================
# 7. STATISTICAL CALCULATIONS
# ==================================================

def avg(values):

    values = [
        value
        for value in values
        if value is not None
    ]

    return (
        round(mean(values), 3)
        if values
        else None
    )


def evaluation(rows):

    matched = [

        row

        for row in rows

        if row["evaluation_status"] == "matched"
    ]

    errors = [

        row["predicted"] - row["outcome"]

        for row in matched
    ]

    baseline = [

        row["current"] - row["outcome"]

        for row in matched
    ]

    mae = (

        mean(map(abs, errors))

        if errors

        else None
    )

    base_mae = (

        mean(map(abs, baseline))

        if baseline

        else None
    )

    return {

        "matched": len(matched),

        "pending": sum(

            row["evaluation_status"] == "pending"

            for row in rows
        ),

        "missing_outcome": sum(

            row["evaluation_status"] == "missing_outcome"

            for row in rows
        ),

        "invalid_issue_time": sum(

            row["evaluation_status"] == "invalid_issue_time"

            for row in rows
        ),

        "mae": mae,

        "rmse": (

            math.sqrt(
                mean(error * error for error in errors)
            )

            if errors

            else None
        ),

        "persistence_mae": base_mae,

        "improvement_percent": (

            100 * (base_mae - mae) / base_mae

            if base_mae

            else None
        )
    }


# ==================================================
# 8. FORECAST AND POLLUTANT STATISTICS
# ==================================================

def stats(rows):

    values = [
        row["predicted"]
        for row in rows
    ]

    return {

        "count": len(rows),

        "current": avg([

            row["current"]

            for row in rows
        ]),

        "predicted": avg(values),

        "minimum": (

            min(values)
            if values
            else None
        ),

        "maximum": (

            max(values)
            if values
            else None
        ),

        "alerts": sum(
            value >= 201
            for value in values
        ),

        "pollutants": {

            key: avg([
                row[key]
                for row in rows
            ])

            for key in POLLUTANTS
        }
    }


# ==================================================
# 9. MONITORING RELIABILITY ANALYTICS
# ==================================================

def monitoring_stats(
    session,
    start,
    stop,
    city
):

    query = select(

        MonitoringLog.city,

        MonitoringLog.status,

        func.count()

    ).where(

        MonitoringLog.finished_at >= start,

        MonitoringLog.finished_at < stop
    )

    if city:

        query = query.where(
            MonitoringLog.city == city
        )

    counts = defaultdict(Counter)

    for name, status, count in session.execute(

        query.group_by(

            MonitoringLog.city,

            MonitoringLog.status
        )

    ):

        counts[name][status] += count

    result = []

    for name in ([city] if city else CITIES):

        c = counts[name]

        total = sum(c.values())

        result.append({

            "city": name,

            "total": total,

            "saved": c["saved"],

            "reused": c["reused"],

            "error": c["error"],

            "success_rate": (

                100 * (c["saved"] + c["reused"]) / total

                if total

                else None
            )
        })

    return result


# ==================================================
# 10. AVAILABLE MODEL VERSIONS API
# ==================================================

@router.get("/versions")
def versions():

    current = model_version()

    with Session(db.engine) as session:

        values = session.scalars(

            select(
                TemporalRecord.model_version
            ).distinct()

        ).all()

    return {

        "current": current,

        "versions": sorted(
            set(values) | {current}
        )
    }


# ==================================================
# 11. MAIN ANALYTICS API
# ==================================================

@router.get("/summary")
def summary(params=Depends(filters)):

    start, stop, city, version = params

    now = datetime.now(timezone.utc)

    with Session(db.engine) as session:

        # Include one additional day so forecasts
        # issued near the selected period's end
        # can still be matched to their outcomes.

        records = read_records(

            session,

            start,

            stop + timedelta(days=1),

            city,

            version
        )

        rows = analyze_records(

            records,

            start,

            stop,

            now
        )

        monitoring = monitoring_stats(

            session,

            start,

            stop,

            city
        )

    groups = defaultdict(list)

    for row in rows:

        groups[
            row["observed_at"].date()
        ].append(row)

    daily = []

    day = start.date()

    while day < stop.date():

        items = groups[day]

        daily.append({

            "date": day.isoformat(),

            **stats(items),

            "evaluation": evaluation(items)
        })

        day += timedelta(days=1)

    return {

        "model_version": version,

        "generated_at": now.isoformat(),

        "summary": stats(rows),

        "evaluation": evaluation(rows),

        "daily": daily,

        "cities": [

            {

                "city": name,

                **stats(items),

                "evaluation": evaluation(items)
            }

            for name in ([city] if city else CITIES)

            for items in [[

                row

                for row in rows

                if row["city"] == name
            ]]
        ],

        "monitoring": monitoring
    }


# ==================================================
# 12. CSV REPORT EXPORT API
# ==================================================

@router.get("/export")
def export(params=Depends(filters)):

    start, stop, city, version = params

    with Session(db.engine) as session:

        records = read_records(

            session,

            start,

            stop + timedelta(days=1),

            city,

            version
        )

        rows = analyze_records(

            records,

            start,

            stop,

            datetime.now(timezone.utc)
        )

    output = io.StringIO(newline="")

    writer = csv.writer(output)

    columns = [

        "id",

        "city",

        "observed_at",

        "target_at",

        "created_at",

        "model_version",

        "current",

        "predicted",

        "category",

        *POLLUTANTS,

        "outcome",

        "evaluation_status"
    ]

    writer.writerow(

        columns + ["absolute_error"]
    )

    for row in rows:

        values = []

        for key in columns:

            value = row[key]

            if isinstance(value, datetime):

                value = value.isoformat()

            # Protect spreadsheet applications
            # against CSV formula injection.

            elif (

                isinstance(value, str)

                and value.lstrip().startswith((

                    "=",

                    "+",

                    "-",

                    "@",

                    "\t",

                    "\r",

                    "\n"
                ))
            ):

                value = "'" + value

            values.append(value)

        absolute_error = (

            abs(row["predicted"] - row["outcome"])

            if row["outcome"] is not None

            else None
        )

        writer.writerow(

            values + [absolute_error]
        )

    return Response(

        "\ufeff" + output.getvalue(),

        media_type="text/csv; charset=utf-8",

        headers={

            "Content-Disposition": (
                'attachment; filename="airsense_forecasts.csv"'
            ),

            "Cache-Control": "no-store"
        }
    )


# ==================================================
# 13. MODEL EXPLAINABILITY REPORT API
# ==================================================

@router.get("/explanation")
def explanation():

    if not EXPLANATION.is_file():

        raise HTTPException(

            404,

            "Generate the TreeSHAP report first."
        )

    try:

        report = json.loads(

            EXPLANATION.read_text(
                encoding="utf-8"
            )
        )

    except (OSError, ValueError):

        raise HTTPException(

            503,

            "Explanation report is unavailable."

        ) from None

    if report.get("model_version") != model_version():

        raise HTTPException(

            409,

            "Explanation belongs to another model version."
        )

    return report