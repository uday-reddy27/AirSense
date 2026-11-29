#!/bin/sh

(
    set -eu

    AIRSENSE_APP_PASSWORD="$(cat /run/secrets/db_app_password)"

    if [ -z "$AIRSENSE_APP_PASSWORD" ]; then
        echo "Application database password is missing."
        exit 1
    fi

    export AIRSENSE_APP_PASSWORD

    psql \
        --username "$POSTGRES_USER" \
        --dbname postgres \
        --set ON_ERROR_STOP=1 <<'SQL'

\getenv app_password AIRSENSE_APP_PASSWORD

CREATE ROLE airsense_user
    WITH LOGIN
    PASSWORD :'app_password'
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION;

CREATE DATABASE airsense_db
    OWNER airsense_user
    ENCODING 'UTF8';

REVOKE CONNECT ON DATABASE airsense_db FROM PUBLIC;

SQL

    unset AIRSENSE_APP_PASSWORD

    echo "AirSense database and application role created."
)