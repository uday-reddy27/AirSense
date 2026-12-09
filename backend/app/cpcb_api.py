"""Read-only public endpoints; requests never invoke the government provider."""
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError
from .cpcb import CITIES, POLLUTANTS, SOURCE_URL, FRESH_HOURS, RETENTION_HOURS
from . import cpcb_store

router = APIRouter(prefix='/api/cpcb', tags=['CPCB ground stations'])


def engine():
    from .database import engine as db_engine
    return db_engine


def city_check(city):
    if city not in CITIES:
        raise HTTPException(422, 'Unsupported CPCB collection city')


@router.get('/cities')
def cities():
    return dict(cities=list(CITIES), source=SOURCE_URL, freshness_hours=FRESH_HOURS, retention_hours=RETENTION_HOURS)


@router.get('/latest')
def latest(city: str = Query('Hyderabad', max_length=32)):
    city_check(city)
    try:
        db = engine()
        if not cpcb_store.available(db):
            return dict(city=city, status='not-configured', source=SOURCE_URL, records=[])
        result = cpcb_store.latest(db, city)
    except SQLAlchemyError:
        raise HTTPException(503, 'CPCB storage unavailable') from None
    if result is None:
        return dict(city=city, status='no-snapshot', source=SOURCE_URL, records=[])
    return {**result, 'status': 'available'}


@router.get('/history')
def history(city: str = Query(..., max_length=32), station_id: str = Query(..., pattern=r'^[a-f0-9]{64}$'),
            pollutant: str = Query(..., max_length=8), limit: int = Query(100, ge=1, le=200)):
    city_check(city)
    if pollutant not in POLLUTANTS:
        raise HTTPException(422, 'Unsupported pollutant')
    try:
        db = engine()
        rows = cpcb_store.history(db, city, station_id, pollutant, limit) if cpcb_store.available(db) else []
    except SQLAlchemyError:
        raise HTTPException(503, 'CPCB storage unavailable') from None
    return dict(city=city, source=SOURCE_URL, records=rows)
