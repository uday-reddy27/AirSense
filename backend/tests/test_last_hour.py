"""The hourly feed is an extra: right numbers when it works, no harm when it does not."""

import asyncio
from datetime import datetime
from pathlib import Path

import pytest

from app import last_hour
from app.cpcb import IST, build_snapshot

XML = (Path(__file__).parent / "hourly_sample.xml").read_bytes()
NOW = datetime(2026, 12, 29, 15, 0, tzinfo=IST)
KOKAPET = "Kokapet, Hyderabad - TSPCB"


def test_parses_real_feed_extract():
    found = last_hour.parse(XML, NOW)
    assert found[last_hour.station_key(KOKAPET)] == {"aqi": 97, "at": "2026-12-29T14:00:00+05:30"}
    assert found[last_hour.station_key("Central University, Hyderabad - TSPCB")]["aqi"] == 25


def test_stale_readings_are_not_called_last_hour():
    assert last_hour.parse(XML, datetime(2026, 12, 29, 19, 0, tzinfo=IST)) == {}


def test_needs_three_pollutants_including_pm():
    rows = "".join(f'<Pollutant_Index id="{p}" Hourly_sub_index="40"/>' for p in ("NO2", "SO2", "CO"))
    xml = f'<AqIndex><Station id="X" lastupdate="29-12-2026 14:00:00">{rows}</Station></AqIndex>'
    assert last_hour.parse(xml.encode(), NOW) == {}


def test_rejects_entity_declarations():
    with pytest.raises(ValueError):
        last_hour.parse(b'<!DOCTYPE a [<!ENTITY b "c">]><AqIndex/>', NOW)


def test_apply_adds_station_and_city_values():
    records = [
        {"state": "Telangana", "city": "Hyderabad", "station": KOKAPET, "pollutant_id": p, "avg_value": "50"}
        for p in ("PM2.5", "PM10", "NO2")
    ]
    snap = last_hour.apply(build_snapshot(records), last_hour.parse(XML, NOW))
    assert snap["stations"][0]["last_hour"] == 97
    assert snap["cities"][0]["last_hour"] == 97
    empty = last_hour.apply(build_snapshot(records), {})
    assert empty["cities"][0]["last_hour"] is None


def test_unreachable_feed_is_reported_not_raised(monkeypatch):
    async def boom():
        raise OSError("blocked")

    monkeypatch.setattr(last_hour, "FEED_URL", "https://example.invalid")
    monkeypatch.setattr(last_hour, "_download", boom)
    assert asyncio.run(last_hour.fetch()) == {}
    assert last_hour.status["stations"] == 0 and "blocked" in last_hour.status["error"]
