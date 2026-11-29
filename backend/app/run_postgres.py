
import argparse
import getpass
import os

from sqlalchemy.engine import URL


# ==================================================
# 1. POSTGRESQL CONFIGURATION
# ==================================================

DB_HOST = "127.0.0.1"

DB_PORT = 5432

DB_NAME = "airsense_db"

DB_USER = "airsense_user"


# ==================================================
# 2. SECURE DATABASE CONFIGURATION
# ==================================================

def configure_postgres():

    password = getpass.getpass(

        "PostgreSQL airsense_user password: "

    )

    if not password:

        raise SystemExit(

            "PostgreSQL password is required."
        )

    url = URL.create(

        drivername="postgresql+psycopg",

        username=DB_USER,

        password=password,

        host=DB_HOST,

        port=DB_PORT,

        database=DB_NAME
    )

    # Configure the connection before importing
    # database.py or the FastAPI application.

    os.environ["DATABASE_URL"] = (

        url.render_as_string(
            hide_password=False
        )
    )

    return url


# ==================================================
# 3. DATABASE CONNECTION CHECK
# ==================================================

def verify_database():

    from sqlalchemy import inspect, text

    from .database import (
        engine,
        database_info
    )

    with engine.connect() as connection:

        result = connection.execute(

            text(

                "SELECT current_database() AS db, "
                "current_user AS username"
            )

        ).mappings().one()

        tables = inspect(
            connection
        ).get_table_names()

        print("\nDatabase connection successful")

        print("-" * 55)

        print(
            "Database engine:",
            engine.dialect.name
        )

        print(
            "Database:",
            result["db"]
        )

        print(
            "User:",
            result["username"]
        )

        print(
            "Tables:",
            tables
        )

        print("-" * 55)

        required = {

            "predictions",

            "temporal_forecasts"
        }

        missing = required - set(tables)

        if missing:

            raise RuntimeError(

                "Required tables are missing. "
                "Run app.migrate_postgres first."
            )

        for name in (

            "predictions",

            "temporal_forecasts"

        ):

            count = connection.execute(

                text(

                    f"SELECT COUNT(*) FROM {name}"
                )

            ).scalar_one()

            print(
                f"{name}: {count:,} records"
            )

    return database_info()


# ==================================================
# 4. START AIRSENSE APPLICATION
# ==================================================

def main():

    parser = argparse.ArgumentParser(

        description="AirSense PostgreSQL launcher"
    )

    parser.add_argument(

        "--check",

        action="store_true",

        help="Verify PostgreSQL without starting API"
    )

    args = parser.parse_args()

    print("=" * 60)

    print("AIRSENSE POSTGRESQL STARTUP")

    print("=" * 60)

    # Configure database credentials.

    configure_postgres()

    try:

        info = verify_database()

    except Exception as error:

        raise SystemExit(

            "Database verification failed: "

            + type(error).__name__

            + "\nCheck the PostgreSQL service, "
              "database name, user, password "
              "and migration status."

        ) from None

    if args.check:

        return

    # Retrieve OpenWeather API key securely.

    key = getpass.getpass(

        "\nOpenWeather API key: "

    ).strip()

    if not key:

        raise SystemExit(

            "OpenWeather API key is required."
        )

    os.environ["OPENWEATHER_API_KEY"] = key

    os.environ["DATA_MODE"] = "live"

    os.environ["AUTO_TRAIN_DEMO"] = "false"

    # Preserve original manual prediction model.

    os.environ.pop("MODEL_PATH", None)

    print("\nAirSense configuration")

    print("-" * 55)

    print(
        "Database:",
        info["database"]
    )

    print(
        "Database backend:",
        info["backend"]
    )

    print("Data mode: Live")

    print("Forecast engine: Residual XGBoost")

    print("API URL: http://127.0.0.1:8000")

    print("-" * 55)

    import uvicorn

    uvicorn.run(

        "app.main:app",

        host="127.0.0.1",

        port=8000
    )


if __name__ == "__main__":

    main()