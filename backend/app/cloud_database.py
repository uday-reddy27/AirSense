import os

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


# ==================================================
# 1. CLOUD DATABASE CONFIGURATION
# ==================================================

CA_CERTIFICATE = (
    "/etc/ssl/certs/ca-certificates.crt"
)

CLOUD_DATABASE_NAME = "airsense_db"

ALLOWED_QUERY_PARAMETERS = {
    "sslmode",
    "sslrootcert",
    "channel_binding",
    "gssencmode",
    "connect_timeout"
}


# ==================================================
# 2. CLOUD MODE DETECTION
# ==================================================

def cloud_mode_enabled():

    return (
        os.getenv(
            "AIRSENSE_CLOUD_MODE",
            "off"
        ).strip().lower() == "on"
    )


# ==================================================
# 3. VALIDATE AND NORMALIZE DATABASE URL
# ==================================================

def normalize_cloud_url(raw_url):

    if not raw_url or not raw_url.strip():

        raise RuntimeError(
            "DATABASE_URL is required in cloud mode"
        )

    try:

        url = make_url(raw_url.strip())

    except Exception:

        raise RuntimeError(
            "Invalid cloud database configuration"
        ) from None

    if url.drivername not in {

        "postgresql",
        "postgresql+psycopg"

    }:

        raise RuntimeError(
            "Cloud mode requires PostgreSQL with Psycopg"
        )

    hostname = (url.host or "").lower()

    if (
        not hostname
        or "," in hostname
        or "-pooler" in hostname
        or not hostname.endswith(".neon.tech")
    ):

        raise RuntimeError(
            "A direct Neon PostgreSQL connection is required"
        )

    if url.database != CLOUD_DATABASE_NAME:

        raise RuntimeError(
            "Unexpected cloud database name"
        )

    if not url.username or not url.password:

        raise RuntimeError(
            "Database authentication is required"
        )

    if url.port not in (None, 5432):

        raise RuntimeError(
            "Unexpected PostgreSQL port"
        )

    unsupported_parameters = (

        set(url.query)
        - ALLOWED_QUERY_PARAMETERS
    )

    if unsupported_parameters:

        raise RuntimeError(
            "Unsupported database connection parameters"
        )

    # Force secure PostgreSQL settings.
    # Never preserve weaker SSL settings.

    url = url.set(

        drivername="postgresql+psycopg",

        port=5432,

        query={

            "sslmode": "verify-full",

            "sslrootcert": CA_CERTIFICATE,

            "channel_binding": "require",

            "gssencmode": "disable",

            "connect_timeout": "10"
        }
    )

    return url


# ==================================================
# 4. CREATE CLOUD SQLALCHEMY ENGINE
# ==================================================

def create_cloud_engine(raw_url):

    url = normalize_cloud_url(raw_url)

    certificate = Path(CA_CERTIFICATE)

    if (
        not certificate.is_file()
        or certificate.stat().st_size == 0
    ):

        raise RuntimeError(
            "Trusted CA certificate bundle is missing"
        )

    return create_engine(

        url,

        pool_pre_ping=True,

        pool_size=2,

        max_overflow=1,

        pool_timeout=5,

        pool_recycle=300,

        hide_parameters=True,

        echo=False
    )