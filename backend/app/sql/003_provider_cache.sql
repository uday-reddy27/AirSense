-- Run as the database owner, not the restricted runtime role.
-- Safe to rerun; does not reset the rolling quota.
BEGIN;
CREATE TABLE IF NOT EXISTS public.provider_cache (
    slot integer PRIMARY KEY CHECK (slot >= 0 AND slot < 2048),
    cache_key varchar(64) NOT NULL,
    payload jsonb NOT NULL CHECK (octet_length(payload::text) <= 32768),
    fetched_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS public.provider_budget (
    id integer PRIMARY KEY CHECK (id = 1),
    events jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(events) = 'array' AND jsonb_array_length(events) <= 120),
    utc_day integer NOT NULL DEFAULT -1,
    day_count integer NOT NULL DEFAULT 0 CHECK (day_count >= 0),
    blocked_until double precision NOT NULL DEFAULT 0
);
REVOKE ALL ON public.provider_cache, public.provider_budget FROM PUBLIC;
INSERT INTO public.provider_budget(id) VALUES (1) ON CONFLICT DO NOTHING;
DO $$ BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'airsense_runtime') THEN
        REVOKE ALL ON public.provider_cache, public.provider_budget FROM airsense_runtime;
        GRANT SELECT, INSERT, UPDATE ON public.provider_cache TO airsense_runtime;
        GRANT SELECT, UPDATE ON public.provider_budget TO airsense_runtime;
    END IF;
END $$;
COMMIT;
