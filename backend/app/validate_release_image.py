"""Validate the AirSense unified release image without cloud access."""

import importlib
import os
import sys

from pathlib import Path


VERSION = "13.9.0"

REQUIRED_MODULES = (
    "app.cloud_runtime",
    "app.cloud_database",
    "app.persistent_security",
    "app.unified_runtime",
    "app.scheduled_monitor",
    "app.scheduled_runtime",
    "app.scheduler_health",
    "app.scheduler_health_runtime"
)


# ==================================================
# 1. VALIDATION HELPER
# ==================================================

def require(condition, message):

    if not condition:
        raise RuntimeError(message)


# ==================================================
# 2. RELEASE VALIDATION
# ==================================================

def main():

    try:

        print("=" * 60)
        print("AIRSENSE RELEASE IMAGE VALIDATION")
        print("Version:", VERSION)
        print("=" * 60)

        # ------------------------------------------
        # CHECK 1: Safe validation configuration
        # ------------------------------------------

        require(
            os.getenv("AIRSENSE_CLOUD_MODE") == "off",
            "Cloud mode must be disabled during validation"
        )

        require(
            os.getenv("AIRSENSE_SECURITY") == "off",
            "Application security must be disabled during validation"
        )

        require(
            os.getenv("DATA_MODE") == "demo",
            "Demo mode is required during validation"
        )

        require(
            os.getenv("AIRSENSE_SCHEDULER_ENABLED") == "off",
            "Scheduler must be disabled during validation"
        )

        require(
            os.getenv("DATABASE_URL", "").startswith(
                "sqlite:////tmp/"
            ),
            "Temporary SQLite database required"
        )

        print(
            "PASS 01: Safe validation configuration"
        )

        # ------------------------------------------
        # CHECK 2: Non-root container execution
        # ------------------------------------------

        require(
            hasattr(os, "getuid")
            and os.getuid() != 0,
            "Release image must run as non-root"
        )

        print(
            "PASS 02: Non-root runtime UID",
            os.getuid()
        )

        # ------------------------------------------
        # CHECK 3: Python syntax validation
        # ------------------------------------------

        directory = Path("/app/app")

        require(
            directory.is_dir(),
            "Backend source directory missing"
        )

        files = sorted(
            directory.rglob("*.py")
        )

        require(
            bool(files),
            "No Python source files found"
        )

        for file in files:

            compile(
                file.read_bytes(),
                str(file),
                "exec"
            )

        print(
            "PASS 03: Python syntax validated:",
            len(files),
            "files"
        )

        # ------------------------------------------
        # CHECK 4: Cloud module imports
        # ------------------------------------------

        for name in REQUIRED_MODULES:

            importlib.import_module(name)

        print(
            "PASS 04: Cloud runtime imports"
        )

        # ------------------------------------------
        # CHECK 5: Compiled React frontend
        # ------------------------------------------

        frontend = Path(
            os.getenv(
                "AIRSENSE_FRONTEND_DIR",
                "/app/frontend_dist"
            )
        )

        index = frontend / "index.html"

        assets = frontend / "assets"

        require(
            index.is_file()
            and index.stat().st_size > 0,
            "Compiled frontend index missing"
        )

        require(
            assets.is_dir(),
            "Frontend assets directory missing"
        )

        require(
            any(assets.glob("*.js")),
            "Compiled JavaScript missing"
        )

        require(
            any(assets.glob("*.css")),
            "Compiled CSS missing"
        )

        print(
            "PASS 05: Compiled React frontend"
        )

        # ------------------------------------------
        # CHECK 6: Trained XGBoost model
        # ------------------------------------------

        from .temporal import load_temporal_model

        bundle = load_temporal_model()

        require(
            isinstance(bundle, dict),
            "Invalid temporal model bundle"
        )

        require(
            "model" in bundle,
            "Trained model missing"
        )

        require(
            len(bundle["features"]) == 75,
            "Unexpected temporal feature count"
        )

        require(
            bundle["report"]["beats_persistence"] is True,
            "Temporal persistence benchmark failed"
        )

        print(
            "PASS 06: Validated 75-feature XGBoost model"
        )

        # ------------------------------------------
        # CHECK 7: Database migration
        # ------------------------------------------

        migration = (
            directory
            / "sql"
            / "001_scheduled_monitoring.sql"
        )

        require(
            migration.is_file()
            and migration.stat().st_size > 0,
            "Scheduler migration missing"
        )

        print(
            "PASS 07: Database migration available"
        )

        # ------------------------------------------
        # CHECK 8: Runtime data directory
        # ------------------------------------------

        data_directory = Path("/app/data")

        require(
            data_directory.is_dir(),
            "Runtime data directory missing"
        )

        require(
            os.access(data_directory, os.W_OK),
            "Runtime data directory is not writable"
        )

        print(
            "PASS 08: Writable runtime data directory"
        )

        print()
        print("=" * 60)
        print(
            "All 8 release image validation checks passed."
        )
        print("=" * 60)

        return 0

    except Exception as exc:

        print(
            "Release image validation failed:",
            type(exc).__name__,
            str(exc),
            file=sys.stderr
        )

        return 1


# ==================================================
# 3. ENTRY POINT
# ==================================================

if __name__ == "__main__":

    raise SystemExit(main())