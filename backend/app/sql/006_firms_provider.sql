-- Run as database owner AFTER 005_environment_cloud.sql. No new grants or tables.
-- Re-running preserves existing cache entries, budgets and leases.
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.environment_provider_budget
    DROP CONSTRAINT IF EXISTS environment_provider_budget_provider_check;
ALTER TABLE public.environment_provider_budget
    ADD CONSTRAINT environment_provider_budget_provider_check
    CHECK (provider IN ('cams','openaq','satellite','firms'));
INSERT INTO public.environment_provider_budget(provider) VALUES ('firms') ON CONFLICT DO NOTHING;
COMMIT;
