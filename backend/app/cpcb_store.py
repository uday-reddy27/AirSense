"""Explicitly migrated, bounded CPCB storage; independent of existing model tables."""
from datetime import timedelta
from sqlalchemy import MetaData, Table, Column, String, JSON, Index, select, delete, inspect
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from .cpcb import CITIES, RETENTION_HOURS, utcnow, freshness

metadata = MetaData()
snapshots = Table('cpcb_snapshots', metadata,
                  Column('city', String(32), primary_key=True),
                  Column('payload', JSON, nullable=False))
readings = Table('cpcb_readings', metadata,
                 Column('station_id', String(64), primary_key=True),
                 Column('pollutant', String(8), primary_key=True),
                 Column('observed_at', String(40), primary_key=True),
                 Column('city', String(32), nullable=False),
                 Column('payload', JSON, nullable=False))
Index('ix_cpcb_readings_city_time', readings.c.city, readings.c.observed_at)
MAX_HISTORY_PER_CITY = 20000


def available(engine):
    return all(inspect(engine).has_table(name) for name in ('cpcb_snapshots', 'cpcb_readings'))


def upsert(connection, table, values, keys, update):
    insert = pg_insert if connection.dialect.name == 'postgresql' else sqlite_insert
    stmt = insert(table).values(values)
    connection.execute(stmt.on_conflict_do_update(index_elements=keys, set_={k: getattr(stmt.excluded, k) for k in update}))


def save_snapshot(engine, snapshot, now=None):
    now = now or utcnow()
    city = snapshot['city']
    if city not in CITIES:
        raise ValueError('Unsupported city')
    cutoff = (now - timedelta(hours=RETENTION_HOURS)).isoformat()
    with engine.begin() as c:
        upsert(c, snapshots, dict(city=city, payload=snapshot), ['city'], ['payload'])
        values = [dict(station_id=r['station_id'], pollutant=r['pollutant'], observed_at=r['observed_at'], city=city, payload=r)
                  for r in snapshot['records'] if r['observed_at'] >= cutoff]
        for offset in range(0, len(values), 200):
            upsert(c, readings, values[offset:offset+200], ['station_id', 'pollutant', 'observed_at'], ['payload'])
        c.execute(delete(readings).where(readings.c.observed_at < cutoff))
        # Bound each city's history even if provider timestamps change unexpectedly often.
        keep = select(readings.c.station_id, readings.c.pollutant, readings.c.observed_at).where(readings.c.city == city).order_by(readings.c.observed_at.desc(), readings.c.station_id, readings.c.pollutant).offset(MAX_HISTORY_PER_CITY)
        from sqlalchemy import tuple_
        c.execute(delete(readings).where(readings.c.city == city, tuple_(readings.c.station_id, readings.c.pollutant, readings.c.observed_at).in_(keep)))


def latest(engine, city, now=None):
    with engine.connect() as c:
        result = c.execute(select(snapshots.c.payload).where(snapshots.c.city == city)).scalar_one_or_none()
    if result is None:
        return None
    return {**result, 'records': [{**row, 'freshness': freshness(row, now)} for row in result['records']]}


def history(engine, city, station_id, pollutant, limit, now=None):
    cutoff = ((now or utcnow()) - timedelta(hours=RETENTION_HOURS)).isoformat()
    with engine.connect() as c:
        rows = c.execute(select(readings.c.payload).where(readings.c.city == city, readings.c.station_id == station_id,
                    readings.c.pollutant == pollutant, readings.c.observed_at >= cutoff).order_by(readings.c.observed_at.desc()).limit(limit)).scalars().all()
    return rows
