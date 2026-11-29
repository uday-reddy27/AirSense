
import getpass
import os

from .run_postgres import (

    configure_postgres,

    verify_database
)


# ==================================================
# 1. OPERATOR PASSWORD CONFIGURATION
# ==================================================

def operator_password():

    while True:

        password = getpass.getpass(

            "\nAirSense operator password: "
        )

        if not 12 <= len(password) <= 256:

            print(

                "Use a password containing "
                "12 to 256 characters."
            )

            continue

        confirmation = getpass.getpass(

            "Confirm operator password: "
        )

        if password != confirmation:

            print(
                "Passwords do not match."
            )

            continue

        return password


# ==================================================
# 2. SECURE APPLICATION STARTUP
# ==================================================

def main():

    print("=" * 60)

    print("AIRSENSE SECURE BACKEND")

    print("=" * 60)

    configure_postgres()

    try:

        verify_database()

    except Exception as exc:

        raise SystemExit(

            "Database verification failed "
            f"({type(exc).__name__})."

        ) from None

    key = getpass.getpass(

        "\nOpenWeather API key: "

    ).strip()

    if not key:

        raise SystemExit(

            "OpenWeather API key is required."
        )

    password = operator_password()


    # ----------------------------------------------
    # Configure application before importing it
    # ----------------------------------------------

    os.environ["OPENWEATHER_API_KEY"] = key

    os.environ["DATA_MODE"] = "live"

    os.environ["AUTO_TRAIN_DEMO"] = "false"

    os.environ["AIRSENSE_SECURITY"] = "on"

    os.environ["AIRSENSE_OPERATOR_PASSWORD"] = (
        password
    )

    # Local HTTP development only.
    # HTTPS deployment must use Secure cookies.

    os.environ["AIRSENSE_SECURE_COOKIE"] = (
        "false"
    )

    os.environ.pop(

        "MODEL_PATH",

        None
    )

    from .main import app

    # The security module now retains a password
    # digest instead of the plaintext password.

    os.environ.pop(

        "AIRSENSE_OPERATOR_PASSWORD",

        None
    )

    del password


    # ----------------------------------------------
    # Start the local API server
    # ----------------------------------------------

    print("\nSecurity: ENABLED")

    print("Database: PostgreSQL")

    print("Sessions: 8-hour lifetime")

    print("API rate limits: ENABLED")

    print("Forecast cache: ENABLED")

    print("API address: http://127.0.0.1:8000")

    print("=" * 60)

    import uvicorn

    uvicorn.run(

        app,

        host="127.0.0.1",

        port=8000,

        workers=1,

        proxy_headers=False,

        access_log=False
    )


if __name__ == "__main__":

    main()