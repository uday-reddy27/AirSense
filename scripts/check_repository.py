import re
import subprocess
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[1]

MAX_FILE_BYTES = 50 * 1024 * 1024

REQUIRED_MODELS = {
    "backend/models/aqi.joblib",
    "backend/models/aqi.json",
    "backend/models/aqi_temporal.joblib",
    "backend/models/aqi_temporal.json",
    "backend/models/aqi_temporal_shap.json",
}

REQUIRED_FILES = REQUIRED_MODELS | {
    "compose.yaml",
    "backend/Dockerfile",
    "backend/requirements.txt",
    "backend/model-constraints.txt",
    "frontend/Dockerfile",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/nginx.conf",
    "docker/init-db.sh",
    ".github/workflows/ci.yml",
}

BLOCKED_DIRECTORIES = {
    "secrets",
    "credentials",
    "backups",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "dist",
    ".vite",
    "security-audit",
}

BLOCKED_SUFFIXES = {
    ".db",
    ".sqlite",
    ".sqlite3",
    ".dump",
    ".backup",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".bak",
    ".tmp",
    ".log",
    ".csv",
    ".zip",
    ".7z",
}

PATTERNS = {
    "AWS access key": re.compile(
        rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    ),
    "Private key": re.compile(
        rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"
    ),
    "Hardcoded OpenWeather key": re.compile(
        rb"""OPENWEATHER_API_KEY["']?\s*[:=]\s*["'][a-fA-F0-9]{32}["']"""
    ),
    "GitHub token": re.compile(
        rb"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b"
    ),
}


def git(*args):

    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Git command failed. Check repository setup."
        )

    return result.stdout


def local_secret_values():

    directory = ROOT / "secrets"

    values = []

    for name in (
        "db_admin_password",
        "db_app_password",
        "openweather_key",
        "operator_password",
    ):

        path = directory / name

        if path.is_file():

            value = path.read_bytes().rstrip(
                b"\r\n"
            )

            if value:
                values.append((name, value))

    return values


def blocked_path(name):

    path = PurePosixPath(name.lower())

    if any(
        part in BLOCKED_DIRECTORIES
        for part in path.parts
    ):
        return True

    if path.parts[:2] == ("backend", "data"):
        return True

    if path.name.startswith(".env"):
        return path.name != ".env.example"

    if path.name in {
        ".pgpass",
        "pgpass.conf",
        "gitleaks-report.json",
    }:
        return True

    if path.suffix in BLOCKED_SUFFIXES:
        return True

    if path.suffix in {".joblib", ".pkl"}:
        return name not in REQUIRED_MODELS

    return False


def main():

    names = git(
        "ls-files",
        "--cached",
        "-z"
    ).decode("utf-8").split("\0")

    names = sorted({
        name for name in names if name
    })

    if not names:
        raise RuntimeError(
            "No files are staged. Run git add first."
        )

    failures = []

    for name in sorted(
        REQUIRED_FILES - set(names)
    ):
        failures.append(
            f"Required file missing: {name}"
        )

    secrets = local_secret_values()

    for name in names:

        if blocked_path(name):

            failures.append(
                f"Prohibited file in Git index: {name}"
            )

            continue

        size = int(
            git("cat-file", "-s", f":{name}").strip()
        )

        if size > MAX_FILE_BYTES:

            failures.append(
                f"File exceeds project size limit: {name}"
            )

            continue

        content = git("show", f":{name}")

        for secret_name, value in secrets:

            if value in content:

                failures.append(
                    f"Local secret match ({secret_name}): {name}"
                )

        # Scan likely text files for common
        # credential patterns.

        if b"\0" not in content:

            for label, pattern in PATTERNS.items():

                if pattern.search(content):

                    failures.append(
                        f"Possible {label}: {name}"
                    )

        # Ensure shell scripts have LF line endings.

        if name.endswith(".sh") and b"\r\n" in content:

            failures.append(
                f"Shell script uses CRLF: {name}"
            )

    print("=" * 60)
    print("AIRSENSE REPOSITORY VALIDATION")
    print("=" * 60)

    print("Tracked files checked:", len(names))
    print("Required model files:", len(REQUIRED_MODELS))
    print("Local secret values checked:", len(secrets))

    if failures:

        for failure in failures:
            print("FAILED:", failure)

        raise SystemExit(
            "\nRepository validation FAILED. Do not push."
        )

    print("\nRepository validation PASSED.")
    print("No prohibited files or checked secret matches found.")
    print("Git history still requires separate secret scanning.")


if __name__ == "__main__":
    main()