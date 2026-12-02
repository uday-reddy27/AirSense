"""Scheduler-aware health reporting for AirSense."""

import logging

from datetime import datetime, timedelta, timezone
from html import escape

from fastapi import HTTPException
from sqlalchemy import text
from starlette.responses import HTMLResponse, JSONResponse


VERSION = "13.8.4"

CITIES = (
    "Hyderabad",
    "Delhi",
    "Mumbai",
    "Bengaluru",
    "Chennai",
    "Kolkata"
)

HISTORY_HOURS = 24

GRACE_MINUTE = 20

FIRST_RUN_MINUTE = 10

logger = logging.getLogger(
    "airsense.scheduler_health"
)


# ==================================================
# 1. HOURLY SCHEDULING WINDOWS
# ==================================================

def hour_start(value):

    return value.astimezone(
        timezone.utc
    ).replace(
        minute=0,
        second=0,
        microsecond=0
    )


def expected_slot(now):

    now = now.astimezone(timezone.utc)

    current = hour_start(now)

    if now.minute < GRACE_MINUTE:

        return current - timedelta(hours=1)

    return current


def next_cycle(now):

    now = now.astimezone(timezone.utc)

    candidate = hour_start(now) + timedelta(
        minutes=FIRST_RUN_MINUTE
    )

    if candidate <= now:

        candidate += timedelta(hours=1)

    return candidate


# ==================================================
# 2. BUILD SCHEDULER HEALTH REPORT
# ==================================================

def build_status(now, rows, enabled=True):

    now = now.astimezone(timezone.utc)

    current = hour_start(now)

    expected = expected_slot(now)

    history_start = expected - timedelta(
        hours=HISTORY_HOURS - 1
    )

    grouped = {}

    latest = {}

    for row in rows:

        city = row["city"]

        if city not in CITIES:

            continue

        slot = row["slot_utc"].astimezone(
            timezone.utc
        )

        if not history_start <= slot <= current:

            continue

        grouped.setdefault(
            slot, {}
        )[city] = row

        if (
            city not in latest
            or slot > latest[city]["slot_utc"]
        ):

            latest[city] = row

    expected_rows = grouped.get(expected, {})

    current_rows = grouped.get(current, {})

    completed = len(expected_rows)

    missing = [
        city for city in CITIES
        if city not in expected_rows
    ]

    city_status = []

    for city in CITIES:

        record = expected_rows.get(city)

        last_record = latest.get(city)

        city_status.append({

            "city": city,

            "status": (
                "completed"
                if record is not None
                else "missing"
            ),

            "outcome": (
                record["outcome"]
                if record is not None
                else None
            ),

            "forecast_id": (
                record["forecast_id"]
                if record is not None
                else None
            ),

            "completed_at": (
                record["completed_at"].isoformat()
                if record is not None
                else None
            ),

            "last_success_at": (
                last_record["completed_at"].isoformat()
                if last_record is not None
                else None
            ),

            "last_success_slot": (
                last_record["slot_utc"].isoformat()
                if last_record is not None
                else None
            )
        })

    # ----------------------------------------------
    # Build the last 24 due hourly slots.
    # The current unfinished slot is excluded.
    # ----------------------------------------------

    history = []

    total_completed = 0

    total_saved = 0

    total_reused = 0

    for offset in range(HISTORY_HOURS):

        slot = expected - timedelta(
            hours=offset
        )

        records = grouped.get(slot, {})

        saved = sum(
            row["outcome"] == "saved"
            for row in records.values()
        )

        reused = sum(
            row["outcome"] == "reused"
            for row in records.values()
        )

        count = len(records)

        total_completed += count

        total_saved += saved

        total_reused += reused

        history.append({

            "slot_utc": slot.isoformat(),

            "completed": count,

            "expected": len(CITIES),

            "saved": saved,

            "reused": reused,

            "missing": len(CITIES) - count,

            "status": (
                "complete"
                if count == len(CITIES)
                else "partial"
                if count > 0
                else "no_runs"
            )
        })

    total_expected = (
        HISTORY_HOURS * len(CITIES)
    )

    # ----------------------------------------------
    # Determine scheduler health.
    # ----------------------------------------------

    if not enabled:

        state = "scheduled_disabled"

    elif completed == len(CITIES):

        state = "scheduled_healthy"

    elif completed > 0:

        state = "scheduled_partial"

    elif total_completed > 0 or current_rows:

        state = "scheduled_overdue"

    else:

        state = "scheduled_no_recent_runs"

    healthy = (
        enabled
        and completed == len(CITIES)
    )

    return {

        "version": VERSION,

        "mode": "scheduled",

        "enabled": enabled,

        # Existing React sidebar compatibility.

        "state": state,

        "fresh": healthy,

        "active_city": None,

        "next_run_at": (
            next_cycle(now).isoformat()
            if enabled
            else None
        ),

        # Detailed scheduler health.

        "checked_at": now.isoformat(),

        "expected_slot": expected.isoformat(),

        "current_slot": current.isoformat(),

        "grace_minute_utc": GRACE_MINUTE,

        "completed_cities": completed,

        "expected_cities": len(CITIES),

        "current_slot_completed": len(current_rows),

        "missing_cities": missing,

        "cities": city_status,

        "last_24_hours": {

            "completed": total_completed,

            "expected": total_expected,

            "saved": total_saved,

            "reused": total_reused,

            "missing": (
                total_expected - total_completed
            ),

            "coverage_percent": round(
                total_completed
                / total_expected
                * 100,
                2
            )
        },

        "hourly_history": history
    }


# ==================================================
# 3. READ SCHEDULER DATA FROM POSTGRESQL
# ==================================================

def read_status(enabled, configured):

    if not enabled:

        return build_status(
            datetime.now(timezone.utc),
            [],
            enabled=False
        )

    if not configured:

        raise RuntimeError(
            "Scheduler configuration unavailable"
        )

    from . import database as db

    if (
        not db.CLOUD_MODE
        or db.DATABASE_BACKEND != "postgresql"
    ):

        raise RuntimeError(
            "Cloud PostgreSQL required"
        )

    with db.engine.begin() as connection:

        connection.execute(
            text(
                """
                SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
                """
            )
        )

        connection.execute(
            text(
                "SET LOCAL statement_timeout = '5s'"
            )
        )

        now = connection.execute(
            text("SELECT CURRENT_TIMESTAMP")
        ).scalar_one()

        expected = expected_slot(now)

        start = expected - timedelta(
            hours=HISTORY_HOURS - 1
        )

        end = hour_start(now)

        rows = connection.execute(

            text(
                """
                SELECT
                    slot_utc,
                    city,
                    forecast_id,
                    outcome,
                    completed_at
                FROM public.scheduled_monitoring_runs
                WHERE slot_utc >= :start
                  AND slot_utc <= :end
                ORDER BY slot_utc DESC, city
                """
            ),

            {
                "start": start,
                "end": end
            }

        ).mappings().all()

    return build_status(
        now,
        rows,
        enabled=True
    )


# ==================================================
# 4. HTML DASHBOARD RENDERING
# ==================================================

def safe(value):

    return escape(
        str(value)
        if value is not None
        else "-"
    )


def render_dashboard(data):

    summary = data["last_24_hours"]

    city_rows = []

    for city in data["cities"]:

        css = (
            "good"
            if city["status"] == "completed"
            else "warn"
        )

        city_rows.append(
            f"""
            <tr>
                <td>{safe(city["city"])}</td>
                <td class="{css}">
                    {safe(city["status"].title())}
                </td>
                <td>{safe(city["outcome"])}</td>
                <td>{safe(city["forecast_id"])}</td>
                <td>
                    {safe(city["last_success_at"])}
                </td>
            </tr>
            """
        )

    history_rows = []

    for item in data["hourly_history"]:

        css = (
            "good"
            if item["status"] == "complete"
            else "warn"
        )

        history_rows.append(
            f"""
            <tr>
                <td>{safe(item["slot_utc"])}</td>
                <td>
                    {safe(item["completed"])}
                    / {safe(item["expected"])}
                </td>
                <td>{safe(item["saved"])}</td>
                <td>{safe(item["reused"])}</td>
                <td>{safe(item["missing"])}</td>
                <td class="{css}">
                    {safe(item["status"])}
                </td>
            </tr>
            """
        )

    status_class = (
        "good" if data["fresh"] else "warn"
    )

    state = data["state"].replace(
        "_", " "
    ).title()

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport"
      content="width=device-width, initial-scale=1">
<title>AirSense | Cloud Monitoring</title>

<style>
:root {{
    color-scheme: dark;
    font-family: Arial, sans-serif;
    background: #0b141b;
    color: #e7f2f2;
}}
* {{
    box-sizing: border-box;
}}
body {{
    margin: 0;
}}
main {{
    max-width: 1280px;
    margin: auto;
    padding: 32px 24px;
}}
header {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 16px;
    margin-bottom: 28px;
}}
h1 {{
    margin: 8px 0;
    font-size: 30px;
}}
h2 {{
    margin-top: 0;
    font-size: 19px;
}}
p {{
    line-height: 1.6;
}}
.brand {{
    color: #55d5ac;
    font-weight: bold;
    letter-spacing: 2px;
    font-size: 13px;
}}
.muted {{
    color: #a1b5bc;
    font-size: 13px;
}}
.actions {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
}}
a {{
    color: #c8eee5;
    background: #1b333b;
    padding: 11px 16px;
    border-radius: 8px;
    text-decoration: none;
}}
a:hover {{
    background: #294951;
}}
.grid {{
    display: grid;
    grid-template-columns:
        repeat(auto-fit, minmax(190px, 1fr));
    gap: 15px;
    margin: 20px 0;
}}
.card, .panel {{
    background: #13232c;
    border: 1px solid #29404b;
    border-radius: 14px;
    padding: 20px;
}}
.metric {{
    font-size: 29px;
    font-weight: bold;
    margin: 12px 0;
}}
.good {{
    color: #70dbb2;
}}
.warn {{
    color: #f0c378;
}}
.panel {{
    margin: 20px 0;
}}
.table-wrap {{
    overflow-x: auto;
}}
table {{
    border-collapse: collapse;
    width: 100%;
    font-size: 13px;
}}
th, td {{
    padding: 14px 12px;
    text-align: left;
    border-bottom: 1px solid #29404b;
    white-space: nowrap;
}}
th {{
    color: #a1b5bc;
    font-weight: 500;
}}
footer {{
    margin-top: 30px;
    color: #a1b5bc;
    font-size: 12px;
}}
</style>
</head>

<body>
<main>

<header>
    <div>
        <div class="brand">AIRSENSE / CLOUD</div>
        <h1>Scheduled Monitoring</h1>
        <div class="muted">
            AI-Powered Air Quality Forecasting
        </div>
    </div>

    <div class="actions">
        <a href="/">Main dashboard</a>
        <a href="/api/ops/scheduler/view">
            Refresh
        </a>
    </div>
</header>

<section class="panel">
    <div class="muted">Monitoring health</div>

    <div class="metric {status_class}">
        {safe(state)}
    </div>

    <p class="muted">
        Expected hourly slot:
        {safe(data["expected_slot"])}
    </p>

    <p class="muted">
        Next planned cycle:
        {safe(data["next_run_at"])}
    </p>

    <p class="muted">
        Current hour:
        {safe(data["current_slot_completed"])}
        of 6 cities completed.
    </p>
</section>

<div class="grid">

    <div class="card">
        <div class="muted">Latest due cycle</div>
        <div class="metric">
            {safe(data["completed_cities"])} / 6
        </div>
        <div class="muted">Completed cities</div>
    </div>

    <div class="card">
        <div class="muted">24-hour coverage</div>
        <div class="metric">
            {safe(summary["coverage_percent"])}%
        </div>
        <div class="muted">
            {safe(summary["completed"])}
            / {safe(summary["expected"])} jobs
        </div>
    </div>

    <div class="card">
        <div class="muted">Saved forecasts</div>
        <div class="metric good">
            {safe(summary["saved"])}
        </div>
        <div class="muted">Last 24 due hours</div>
    </div>

    <div class="card">
        <div class="muted">Reused forecasts</div>
        <div class="metric">
            {safe(summary["reused"])}
        </div>
        <div class="muted">Last 24 due hours</div>
    </div>

    <div class="card">
        <div class="muted">Unrecorded executions</div>
        <div class="metric warn">
            {safe(summary["missing"])}
        </div>
        <div class="muted">
            Includes hours before scheduler activation
        </div>
    </div>

</div>

<section class="panel">

<h2>City monitoring status</h2>

<div class="table-wrap">
<table>
<thead>
<tr>
    <th>City</th>
    <th>Status</th>
    <th>Outcome</th>
    <th>Forecast ID</th>
    <th>Latest success (UTC)</th>
</tr>
</thead>
<tbody>
    {"".join(city_rows)}
</tbody>
</table>
</div>

</section>

<section class="panel">

<h2>Hourly execution history</h2>

<div class="table-wrap">
<table>
<thead>
<tr>
    <th>Hourly slot (UTC)</th>
    <th>Completed</th>
    <th>Saved</th>
    <th>Reused</th>
    <th>Unrecorded</th>
    <th>Status</th>
</tr>
</thead>
<tbody>
    {"".join(history_rows)}
</tbody>
</table>
</div>

</section>

<footer>
    AirSense Scheduler {VERSION}
    | Checked at {safe(data["checked_at"])}
    | All timestamps are UTC.
</footer>

</main>
</body>
</html>"""


# ==================================================
# 5. AUTHENTICATED FASTAPI ROUTES
# ==================================================

def install_scheduler_health(
    app,
    enabled,
    configured
):

    def get_report():

        try:

            return read_status(
                enabled,
                configured
            )

        except Exception as exc:

            logger.error(
                "Scheduler health unavailable: %s",
                type(exc).__name__
            )

            raise HTTPException(
                status_code=503,
                detail="Scheduler health unavailable"
            ) from None

    def scheduler_status():

        return JSONResponse(

            get_report(),

            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff"
            }
        )

    def scheduler_dashboard():

        return HTMLResponse(

            render_dashboard(get_report()),

            headers={

                "Cache-Control": "no-store",

                "X-Content-Type-Options": "nosniff",

                "X-Frame-Options": "DENY",

                "Content-Security-Policy": (
                    "default-src 'none'; "
                    "style-src 'unsafe-inline'; "
                    "base-uri 'none'; "
                    "frame-ancestors 'none'"
                )
            }
        )

    app.add_api_route(

        "/api/ops/scheduler",

        scheduler_status,

        methods=["GET"],

        tags=["Scheduler"]
    )

    app.add_api_route(

        "/api/ops/scheduler/view",

        scheduler_dashboard,

        methods=["GET"],

        include_in_schema=False
    )


# ==================================================
# 6. LEGACY WORKER STATUS COMPATIBILITY
# ==================================================

class WorkerStatusAlias:

    def __init__(self, app, enabled):

        self.app = app

        self.enabled = enabled

    async def __call__(
        self,
        scope,
        receive,
        send
    ):

        if (

            self.enabled

            and scope["type"] == "http"

            and scope["method"] == "GET"

            and scope.get("path")
                == "/api/ops/worker"
        ):

            scope = dict(scope)

            scope["path"] = (
                "/api/ops/scheduler"
            )

            scope["raw_path"] = (
                b"/api/ops/scheduler"
            )

        await self.app(
            scope,
            receive,
            send
        )