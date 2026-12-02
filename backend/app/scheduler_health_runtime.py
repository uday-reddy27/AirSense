"""AirSense unified cloud runtime with scheduler health."""

import logging
import os

from .cloud_runtime import (
    DeferredApplication,
    load_application
)

from .unified_runtime import (
    UnifiedApplication
)

from .scheduled_runtime import (
    ScheduledApplication,
    valid_token
)

from .scheduler_health import (
    WorkerStatusAlias,
    install_scheduler_health
)


VERSION = "13.8.4"


# ==================================================
# 1. APPLICATION LOADER
# ==================================================

def create_loader(enabled, configured):

    def loader():

        app, dispose = load_application()

        try:

            install_scheduler_health(

                app,

                enabled=enabled,

                configured=configured
            )

            return app, dispose

        except BaseException:

            dispose()

            raise

    return loader


# ==================================================
# 2. APPSAIL APPLICATION ENTRY POINT
# ==================================================

def main():

    import uvicorn

    logging.basicConfig(

        level=logging.INFO,

        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s: %(message)s"
        )
    )

    # Prevent provider URL credentials
    # from appearing in HTTP client logs.

    logging.getLogger(
        "httpx"
    ).setLevel(logging.CRITICAL + 1)

    logging.getLogger(
        "httpcore"
    ).setLevel(logging.CRITICAL + 1)

    enabled = (

        os.environ.get(

            "AIRSENSE_SCHEDULER_ENABLED",

            "off"

        ).strip().lower() == "on"
    )

    token = os.environ.get(

        "AIRSENSE_SCHEDULER_TOKEN",

        ""
    )

    configured = valid_token(token)

    directory = os.environ.get(

        "AIRSENSE_FRONTEND_DIR",

        "/app/frontend_dist"
    )

    port = int(

        os.environ.get(

            "X_ZOHO_CATALYST_LISTEN_PORT",

            "8000"
        )
    )

    # Existing deferred ML initialization.

    runtime = DeferredApplication(

        loader=create_loader(
            enabled,
            configured
        )
    )

    # Existing React hosting and API forwarding.

    unified = UnifiedApplication(

        directory,

        runtime=runtime
    )

    # Connect the existing worker-health URL
    # to scheduler-aware health reporting.

    health_aware = WorkerStatusAlias(

        app=unified,

        enabled=enabled
    )

    # Preserve dedicated scheduler authentication.

    application = ScheduledApplication(

        app=health_aware,

        runtime=runtime,

        enabled=enabled,

        token=token
    )

    uvicorn.run(

        application,

        host="0.0.0.0",

        port=port,

        workers=1,

        lifespan="on",

        proxy_headers=False,

        access_log=False,

        timeout_keep_alive=5,

        limit_concurrency=80
    )


if __name__ == "__main__":

    main()