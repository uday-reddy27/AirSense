"""Operator-only local collector. Run --probe first; --once or --watch after migration."""
import argparse
import getpass
import logging
import os
import time
import httpx
from sqlalchemy import create_engine, text
from .cpcb import CITIES, fetch_city, ProviderError
from .cpcb_store import metadata, available, save_snapshot
from .run_postgres import configure_postgres

LOCK = 73155025


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ('probe', 'migrate', 'once', 'watch'):
        mode.add_argument('--' + name, action='store_true')
    parser.add_argument('--city', choices=CITIES, action='append')
    parser.add_argument('--read-timeout', type=int, choices=(45, 90, 120), default=45,
                        help='Read inactivity timeout in seconds; default 45')
    args = parser.parse_args()
    cities = args.city or (['Hyderabad'] if args.probe else CITIES)
    # The URL contains a key; avoid request-level logging.
    for name in ('httpx', 'httpcore'):
        logging.getLogger(name).setLevel(logging.WARNING)
    if args.migrate:
        engine = create_engine(configure_postgres(), hide_parameters=True)
        try:
            metadata.create_all(engine)
            print('CPCB tables ready.')
        except Exception as exc:
            raise SystemExit(f'Migration failed ({type(exc).__name__}); use the database owner.') from None
        finally:
            engine.dispose()
        return
    key = (os.getenv('CPCB_API_KEY') or getpass.getpass('data.gov.in API key: ')).strip()
    if not key:
        raise SystemExit('A government API key is required.')
    with httpx.Client(timeout=httpx.Timeout(args.read_timeout, connect=15), follow_redirects=False) as client:
        if args.probe:
            try:
                for city in cities:
                    result = fetch_city(client, key, city)
                    print(f'{city}: {len(result["records"])} normalized records; {result["rejected"]} rejected; '
                          f'{sum(r["unit"] is not None for r in result["records"])} explicit recognized units; '
                          f'{sum(r["latitude"] is not None for r in result["records"])} coordinate records')
            except ProviderError as exc:
                raise SystemExit(str(exc)) from None
            return
        engine = create_engine(configure_postgres(), hide_parameters=True, pool_pre_ping=True)
        try:
            if not available(engine):
                raise SystemExit('Run --migrate before collecting.')
            with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as lock:
                if not lock.execute(text('SELECT pg_try_advisory_lock(:id)'), {'id': LOCK}).scalar_one():
                    raise SystemExit('Another CPCB collector is running.')
                pid = lock.execute(text('SELECT pg_backend_pid()')).scalar_one()
                while True:
                    failed = False
                    for city in cities:
                        try:
                            if lock.invalidated or lock.execute(text('SELECT pg_backend_pid()')).scalar_one() != pid:
                                raise SystemExit('Collector lock lost.')
                            snapshot = fetch_city(client, key, city)
                            if lock.invalidated or lock.execute(text('SELECT pg_backend_pid()')).scalar_one() != pid:
                                raise SystemExit('Collector lock lost.')
                            save_snapshot(engine, snapshot)
                            print(f'{city}: saved {len(snapshot["records"])} records; rejected {snapshot["rejected"]}', flush=True)
                        except ProviderError as exc:
                            failed = True
                            print(f'{city}: {exc}; previous snapshot retained.', flush=True)
                            # Stop this cycle on provider errors, especially quota/credential failures.
                            break
                    if not args.watch:
                        return 1 if failed else 0
                    time.sleep(3600)
        except KeyboardInterrupt:
            return 0
        except Exception as exc:
            raise SystemExit(f'Collector stopped ({type(exc).__name__}).') from None
        finally:
            engine.dispose()


if __name__ == '__main__':
    raise SystemExit(main())
