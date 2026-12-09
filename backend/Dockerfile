FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OMP_NUM_THREADS=2 \
    OPENBLAS_NUM_THREADS=2 \
    MKL_NUM_THREADS=2

WORKDIR /app

# Linux runtime libraries required by XGBoost
# and the scientific Python environment.

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgomp1 \
        libstdc++6 \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install application dependencies and preserve
# the existing model's ML library versions.

COPY requirements.txt model-constraints.txt ./

RUN python -m pip install --no-cache-dir \
        -r requirements.txt \
        -c model-constraints.txt \
    && python -m pip check

# Upgrade pip to address known security vulnerabilities.
RUN python -m pip install --no-cache-dir --upgrade pip==26.3 \
    && python -m pip --version \
    && python -m pip check

# Apply Debian security updates, including packages inherited from the
# base image. Preserve the existing PAM, zstd and zlib security upgrades.
# CVE-2026-53613 (util-linux) and CVE-2026-136270 (glibc).
RUN set -eu; \
    apt-get update; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y \
        --only-upgrade \
        --no-install-recommends \
        libpam-modules \
        libpam-modules-bin \
        libpam-runtime \
        libpam0g \
        libzstd1 \
        zlib1g \
        bsdutils \
        libblkid1 \
        libmount1 \
        libsmartcols1 \
        libuuid1 \
        mount \
        util-linux \
        util-linux-extra \
        libc-bin \
        libc6; \
    for pkg in bsdutils libblkid1 libmount1 libsmartcols1 libuuid1 mount util-linux util-linux-extra; do \
        version="$(dpkg-query -W -f='${Version}' "$pkg")"; \
        test "$(dpkg-query -W -f='${db:Status-Status}' "$pkg")" = installed; \
        echo "$pkg: $version"; \
        case "$pkg" in \
            bsdutils) minimum='1:2.38.1-5+deb12u4' ;; \
            *) minimum='2.38.1-5+deb12u4' ;; \
        esac; \
        dpkg --compare-versions "$version" ge "$minimum" || { echo "ERROR: $pkg $version is below required $minimum" >&2; exit 1; }; \
    done; \
    for pkg in libc-bin libc6; do \
        version="$(dpkg-query -W -f='${Version}' "$pkg")"; \
        test "$(dpkg-query -W -f='${db:Status-Status}' "$pkg")" = installed; \
        echo "$pkg: $version"; \
        minimum='2.36-9+deb12u15'; \
        dpkg --compare-versions "$version" ge "$minimum" || { echo "ERROR: $pkg $version is below required $minimum" >&2; exit 1; }; \
    done; \
    apt-get clean; \
    rm -rf /var/lib/apt/lists/*

# Create an unprivileged runtime user.

RUN useradd \
        --create-home \
        --uid 10001 \
        --shell /usr/sbin/nologin \
        airsense

# Copy application source and automated tests.

COPY app ./app

COPY tests ./tests

# Include only the deployed model artifacts.
# Historical training CSVs are not needed for inference.

COPY models/aqi.joblib \
     models/aqi.json \
     models/aqi_temporal.joblib \
     models/aqi_temporal.json \
     models/aqi_temporal_shap.json \
     ./models/

RUN mkdir -p /app/data \
    && chown airsense:airsense /app/data

USER airsense

EXPOSE 8000

CMD ["python", "-m", "app.container_runtime", "backend"]
