-- ==================================================
-- AirSense Phase 13.10.1
-- Restricted PostgreSQL runtime role
--
-- Initial provisioning migration.
-- Execute only once per target database.
-- Password provisioning is performed separately.
-- ==================================================

BEGIN;

DO $$
BEGIN

    IF current_database() <> 'airsense_db' THEN

        RAISE EXCEPTION
            'Incorrect AirSense database';

    END IF;

END
$$;


CREATE ROLE airsense_runtime
    NOLOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION
    NOBYPASSRLS;


GRANT CONNECT
ON DATABASE airsense_db
TO airsense_runtime;


GRANT USAGE
ON SCHEMA public
TO airsense_runtime;


REVOKE CREATE
ON SCHEMA public
FROM airsense_runtime;


GRANT SELECT, INSERT, UPDATE
ON TABLE public.predictions
TO airsense_runtime;


GRANT SELECT, INSERT, UPDATE
ON TABLE public.temporal_forecasts
TO airsense_runtime;


GRANT SELECT, INSERT
ON TABLE public.monitoring_logs
TO airsense_runtime;


GRANT SELECT, INSERT, UPDATE
ON TABLE public.worker_heartbeat
TO airsense_runtime;


GRANT SELECT, INSERT
ON TABLE public.scheduled_monitoring_runs
TO airsense_runtime;


GRANT SELECT, INSERT, UPDATE, DELETE
ON TABLE public.auth_sessions
TO airsense_runtime;


GRANT SELECT, INSERT, UPDATE, DELETE
ON TABLE public.auth_rate_limits
TO airsense_runtime;


DO $$
DECLARE

    table_name TEXT;

    sequence_name TEXT;

BEGIN

    FOREACH table_name IN ARRAY ARRAY[
        'predictions',
        'temporal_forecasts',
        'monitoring_logs',
        'worker_heartbeat'
    ]

    LOOP

        sequence_name := pg_get_serial_sequence(
            'public.' || table_name,
            'id'
        );

        IF sequence_name IS NOT NULL THEN

            EXECUTE format(
                'GRANT USAGE ON SEQUENCE %s '
                'TO airsense_runtime',
                sequence_name::regclass
            );

        END IF;

    END LOOP;

END
$$;


ALTER ROLE airsense_runtime
IN DATABASE airsense_db
SET search_path = public;


ALTER ROLE airsense_runtime
IN DATABASE airsense_db
SET timezone = 'UTC';


DO $$
BEGIN

    IF pg_has_role(
        'airsense_runtime',
        'neon_superuser',
        'MEMBER'
    ) THEN

        RAISE EXCEPTION
            'Runtime role has administrative membership';

    END IF;


    IF has_schema_privilege(
        'airsense_runtime',
        'public',
        'CREATE'
    ) THEN

        RAISE EXCEPTION
            'Runtime role can create tables';

    END IF;


    IF has_database_privilege(
        'airsense_runtime',
        'airsense_db',
        'CREATE'
    ) THEN

        RAISE EXCEPTION
            'Runtime role can create schemas';

    END IF;

END
$$;


COMMIT;