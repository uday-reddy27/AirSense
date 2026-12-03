CREATE TABLE IF NOT EXISTS public.scheduled_monitoring_runs (

    slot_utc TIMESTAMPTZ NOT NULL,
    city VARCHAR(150) NOT NULL,
    forecast_id INTEGER NOT NULL,
    monitoring_log_id INTEGER NOT NULL,
    outcome VARCHAR(20) NOT NULL,

    completed_at TIMESTAMPTZ NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT scheduled_monitoring_runs_pkey
        PRIMARY KEY (slot_utc, city),

    CONSTRAINT scheduled_monitoring_forecast_fk
        FOREIGN KEY (forecast_id)
        REFERENCES public.temporal_forecasts(id),

    CONSTRAINT scheduled_monitoring_log_fk
        FOREIGN KEY (monitoring_log_id)
        REFERENCES public.monitoring_logs(id),

    CONSTRAINT scheduled_monitoring_outcome_check
        CHECK (outcome IN ('saved', 'reused')),

    CONSTRAINT scheduled_monitoring_city_check
        CHECK (
            city IN (
                'Hyderabad',
                'Delhi',
                'Mumbai',
                'Bengaluru',
                'Chennai',
                'Kolkata'
            )
        )
);

CREATE INDEX IF NOT EXISTS ix_scheduled_monitoring_city
    ON public.scheduled_monitoring_runs (
        city,
        slot_utc DESC
    );