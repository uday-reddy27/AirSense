"""Install the V2.2 schema on the local development PostgreSQL database only."""
from pathlib import Path
from sqlalchemy import create_engine, text
from .run_postgres import configure_postgres


def main():
    url = configure_postgres()
    if url.host != '127.0.0.1' or url.database != 'airsense_db' or url.username != 'airsense_user':
        raise SystemExit('Local airsense_db only. Use the Neon SQL editor for cloud migration.')
    engine = create_engine(url, hide_parameters=True, connect_args={'connect_timeout': 10})
    try:
        with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
            if connection.execute(text('SELECT current_database()')).scalar_one() != 'airsense_db':
                raise RuntimeError('Unexpected database')
            sql = (Path(__file__).parent / 'sql/003_provider_cache.sql').read_text(encoding='utf-8')
            with connection.connection.driver_connection.cursor() as cursor:
                cursor.execute(sql)
        from .provider_cache import PostgreSQLStore
        PostgreSQLStore(engine).health()
        print('V2.2 provider cache migration completed. Existing forecast data unchanged.')
    except Exception as exc:
        raise SystemExit(f'Cache migration failed ({type(exc).__name__}). Run 003_provider_cache.sql as the local database owner.') from None
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
