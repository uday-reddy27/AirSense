import os
import secrets
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SECRET_DIR = ROOT / "secrets"


def main():

    # Prevent accidental execution against the
    # developer's existing Docker configuration.

    if os.getenv("GITHUB_ACTIONS") != "true":

        raise SystemExit(
            "This program is intended only for GitHub Actions."
        )

    if SECRET_DIR.exists():

        raise SystemExit(
            "Secret directory already exists. "
            "Refusing to overwrite."
        )

    SECRET_DIR.mkdir(mode=0o700)

    values = {

        "db_admin_password":
            secrets.token_urlsafe(36),

        "db_app_password":
            secrets.token_urlsafe(36),

        "operator_password":
            secrets.token_urlsafe(36),

        # Placeholder only. CI does not call
        # real environmental data providers.

        "openweather_key":
            "ci-placeholder-not-a-provider-key",
    }

    for name, value in values.items():

        path = SECRET_DIR / name

        with path.open(
            "x",
            encoding="utf-8"
        ) as file:

            file.write(value)

        # Docker's non-root application processes
        # need to read mounted secret files.

        path.chmod(0o644)

    print("Isolated CI credentials created.")
    print("No production credentials are required.")


if __name__ == "__main__":
    main()