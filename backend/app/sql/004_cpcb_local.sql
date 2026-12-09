-- Local PostgreSQL fallback only. Run in airsense_db as the local database owner.
BEGIN;
CREATE TABLE IF NOT EXISTS public.cpcb_snapshots (
    city varchar(32) PRIMARY KEY,
    payload json NOT NULL
);
CREATE TABLE IF NOT EXISTS public.cpcb_readings (
    station_id varchar(64) NOT NULL,
    pollutant varchar(8) NOT NULL,
    observed_at varchar(40) NOT NULL,
    city varchar(32) NOT NULL,
    payload json NOT NULL,
    PRIMARY KEY (station_id,pollutant,observed_at)
);
CREATE INDEX IF NOT EXISTS ix_cpcb_readings_city_time ON public.cpcb_readings (city,observed_at);
REVOKE ALL ON public.cpcb_snapshots, public.cpcb_readings FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON public.cpcb_snapshots TO airsense_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.cpcb_readings TO airsense_user;
COMMIT;
