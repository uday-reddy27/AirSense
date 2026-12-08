"""Scheduled public reads use the validity window, not the generation TTL."""
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import database as db, forecast_store as store, operations


class PublicForecastFreshnessTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 8, 10, 5, tzinfo=timezone.utc)
        self.engine = create_engine('sqlite://', poolclass=StaticPool)
        db.Base.metadata.create_all(self.engine, tables=[store.TemporalRecord.__table__])
        self.addCleanup(self.engine.dispose)

    def record(self, observed, **changes):
        values = dict(observed_at=observed.isoformat(), created_at=observed + timedelta(minutes=70), payload={'current_aqi': 100, 'predicted_aqi': 120, 'observed_at': observed.isoformat(), 'target_at': (observed + timedelta(hours=24)).isoformat()})
        values.update(changes)
        return SimpleNamespace(**values)

    def test_hour_boundary_read_does_not_change_generation_cache(self):
        record = self.record(self.now.replace(minute=0) - timedelta(hours=2))
        self.assertFalse(operations.cache_eligible(record, self.now))
        self.assertTrue(operations.cache_eligible(record, self.now, scheduled_read=True))

    def test_six_hour_limit(self):
        observed = self.now - timedelta(hours=6)
        self.assertTrue(operations.cache_eligible(self.record(observed), self.now, scheduled_read=True))
        self.assertFalse(operations.cache_eligible(self.record(observed - timedelta(seconds=1)), self.now, scheduled_read=True))

    def test_invalid_forecasts_still_rejected(self):
        observed = self.now - timedelta(hours=2)
        for update in [{'target_at': (self.now - timedelta(seconds=1)).isoformat()}, {'target_at': (observed + timedelta(hours=23)).isoformat()}, {'predicted_aqi': float('nan')}, {'current_aqi': 501}, {'predicted_aqi': -1}]:
            with self.subTest(update=update):
                record = self.record(observed)
                record.payload.update(update)
                self.assertFalse(operations.cache_eligible(record, self.now, scheduled_read=True))
        self.assertFalse(operations.cache_eligible(self.record(observed, created_at=self.now + timedelta(seconds=1)), self.now, scheduled_read=True))
        self.assertFalse(operations.cache_eligible(self.record(observed, created_at=observed - timedelta(seconds=1)), self.now, scheduled_read=True))
        self.assertFalse(operations.cache_eligible(self.record(self.now), self.now, scheduled_read=True))

    def test_database_read_filters_city_and_model_and_never_inserts(self):
        with Session(self.engine) as session:
            for city, version, hours in [('Delhi', 'active', 2), ('Delhi', 'old', 1), ('Mumbai', 'active', 1)]:
                record = self.record(self.now.replace(minute=0) - timedelta(hours=hours))
                # Ensure the newest test rows have a valid creation time.
                session.add(store.TemporalRecord(city=city, model_version=version, observed_at=record.observed_at, created_at=min(record.created_at, self.now), payload=record.payload))
            session.commit()
        with patch.object(db, 'engine', self.engine):
            result = operations.cached_forecast('Delhi', 'active', self.now, scheduled_read=True)
            self.assertEqual(result['model_version'], 'active')
            self.assertTrue(result['cache_hit'])
            self.assertIsNone(operations.cached_forecast('Delhi', 'active', self.now))
            self.assertIsNone(operations.cached_forecast('Kolkata', 'active', self.now, scheduled_read=True))
            self.assertIsNone(operations.cached_forecast('Delhi', 'missing', self.now, scheduled_read=True))
        with Session(self.engine) as session:
            self.assertEqual(session.query(store.TemporalRecord).count(), 3)


if __name__ == '__main__':
    unittest.main()
