FROM airsense-frontend:phase11 AS frontend

FROM airsense-backend:phase11

ARG VCS_REF=unknown

LABEL org.opencontainers.image.title="AirSense" \
      org.opencontainers.image.description="AI-Powered Air Quality Prediction and Monitoring" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.version="13.9.0"

WORKDIR /app

COPY --from=frontend /usr/share/nginx/html/ /app/frontend_dist/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1 \
    AIRSENSE_CLOUD_MODE=on \
    AIRSENSE_SECURITY=on \
    AIRSENSE_SECURE_COOKIE=true \
    DATA_MODE=live \
    AUTO_TRAIN_DEMO=false \
    AIRSENSE_SCHEDULER_ENABLED=off \
    AIRSENSE_FRONTEND_DIR=/app/frontend_dist \
    X_ZOHO_CATALYST_LISTEN_PORT=8000

EXPOSE 8000

ENTRYPOINT ["python", "-m", "app.scheduler_health_runtime"]

CMD []