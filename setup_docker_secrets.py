import getpass
import secrets
import sys

from importlib.metadata import (
    PackageNotFoundError,
    version
)
from pathlib import Path


ROOT = Path(__file__).resolve().parent

SECRET_DIR = ROOT / "secrets"

CONSTRAINTS = ROOT / "backend/model-constraints.txt"

ML_PACKAGES = (
    "numpy",
    "pandas",
    "scipy",
    "scikit-learn",
    "xgboost",
    "joblib",
    "threadpoolctl",
)


def save_secret(name, value_factory):

    path = SECRET_DIR / name

    if path.exists():

        if not path.read_text(
            encoding="utf-8"
        ).strip():

            raise RuntimeError(
                f"Existing secret is empty: {name}"
            )

        print(f"Preserved existing secret: {name}")
        return

    value = value_factory()

    if not value.strip():
        raise RuntimeError(
            f"Secret cannot be empty: {name}"
        )

    with path.open(
        "x",
        encoding="utf-8",
        newline="\n"
    ) as file:

        file.write(value)

    print(f"Created secret: {name}")


def operator_password():

    while True:

        password = getpass.getpass(
            "AirSense operator password: "
        )

        if (
            not password.strip()
            or not 12 <= len(password) <= 256
        ):

            print(
                "Password must contain "
                "12 to 256 characters."
            )

            continue

        confirmation = getpass.getpass(
            "Confirm operator password: "
        )

        if confirmation == password:
            return password

        print("Passwords do not match.")


def openweather_key():

    while True:

        key = getpass.getpass(
            "OpenWeather API key: "
        ).strip()

        if key:
            return key

        print("API key is required.")


def save_model_constraints():

    try:

        lines = [
            f"{package}=={version(package)}"
            for package in ML_PACKAGES
        ]

    except PackageNotFoundError as error:

        raise RuntimeError(
            f"Required package is not installed: {error}. "
            "Activate the Python 3.12 backend virtual "
            "environment and run: cd backend && "
            "python -m pip install -r requirements.txt "
            "-c model-constraints.txt"
        ) from None

    CONSTRAINTS.write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8"
    )

    print("\nModel dependency constraints:")

    for line in lines:
        print(line)


def main():

    if sys.version_info[:2] != (3, 12):

        raise RuntimeError(
            "Run this program using your existing "
            "Python 3.12 backend virtual environment."
        )

    print("=" * 60)
    print("AIRSENSE DOCKER CONFIGURATION")
    print("=" * 60)

    save_model_constraints()

    SECRET_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    save_secret(
        "db_admin_password",
        lambda: secrets.token_urlsafe(36)
    )

    save_secret(
        "db_app_password",
        lambda: secrets.token_urlsafe(36)
    )

    save_secret(
        "openweather_key",
        openweather_key
    )

    save_secret(
        "operator_password",
        operator_password
    )

    print("\nDocker configuration completed.")
    print("Secret values were not printed.")
    print("Existing secrets were not overwritten.")
    print("Keep the secrets directory private.")


if __name__ == "__main__":
    main()