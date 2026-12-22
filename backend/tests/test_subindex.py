"""The live CPCB feed publishes sub-indices; the AQI must equal the worst one."""

import pytest

from app.aqi import BREAKPOINTS, concentration, sub_index
from app.cpcb import build_snapshot


@pytest.mark.parametrize("pollutant", BREAKPOINTS)
def test_every_index_round_trips(pollutant):
    for index in range(501):
        assert abs(sub_index(pollutant, concentration(pollutant, index)) - index) <= 1  # band edges may move by one


def rows(**values):
    return [{"state": "Delhi", "city": "Delhi", "station": "X", "pollutant_id": k, "avg_value": str(v), "_index": True} for k, v in values.items()]


def test_station_aqi_is_the_highest_published_sub_index():
    snap = build_snapshot(rows(**{"PM2.5": 150, "PM10": 120, "CO": 45}))
    station = snap["stations"][0]
    assert station["aqi"] == 150 and station["dominant"] == "PM2.5"
    assert station["readings"]["CO"] == pytest.approx(0.9)
    assert snap["ignored_readings"] == 0


def test_out_of_scale_index_is_ignored():
    assert build_snapshot(rows(**{"PM2.5": 900}))["ignored_readings"] == 1
