-- Run as database owner, once per environment. Rerunnable, preserves quotas and cache.
BEGIN;
CREATE TABLE IF NOT EXISTS public.environment_provider_budget (
    provider text PRIMARY KEY CHECK (provider IN ('cams','openaq','satellite')),
    events jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(events)='array' AND jsonb_array_length(events)<=12),
    utc_day date, utc_month date,
    day_count integer NOT NULL DEFAULT 0 CHECK (day_count>=0),
    month_count integer NOT NULL DEFAULT 0 CHECK (month_count>=0),
    blocked_until double precision NOT NULL DEFAULT 0,
    lease_id uuid, lease_until double precision NOT NULL DEFAULT 0
);
INSERT INTO public.environment_provider_budget(provider) VALUES ('cams'),('openaq'),('satellite') ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS public.environment_provider_cache (
    provider text NOT NULL REFERENCES public.environment_provider_budget(provider),
    slot integer NOT NULL CHECK (slot>=0 AND slot<CASE WHEN provider='satellite' THEN 256 ELSE 64 END),
    cache_key varchar(64) NOT NULL,
    payload jsonb NOT NULL CHECK (octet_length(payload::text)<=CASE WHEN provider='satellite' THEN 32768 ELSE 262144 END),
    fetched_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(provider,slot)
);
REVOKE ALL ON public.environment_provider_cache,public.environment_provider_budget FROM PUBLIC;
DO $$ BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='airsense_runtime') THEN
    REVOKE ALL ON public.environment_provider_cache,public.environment_provider_budget FROM airsense_runtime;
    GRANT SELECT,INSERT,UPDATE ON public.environment_provider_cache TO airsense_runtime;
    GRANT SELECT,UPDATE ON public.environment_provider_budget TO airsense_runtime;
  END IF;
END $$;
COMMIT;
