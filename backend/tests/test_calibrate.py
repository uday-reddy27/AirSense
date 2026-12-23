"""The forecast starts at the station reading and drifts back to the model."""

from app.forecast import calibrate

DATA = {"model": "CAMS", "series": [{"t": f"2026-12-23T{h:02d}:00", "aqi": 100, "pm25": 1, "pm10": 1} for h in range(24)], "peak": None}
NOW = "2026-12-23T06:00"


def test_matches_station_now_then_fades_and_keeps_past():
    out = calibrate(DATA, {"aqi": 160, "source": "cpcb"}, NOW)
    values = [p["aqi"] for p in out["series"]]
    assert values[:6] == [100] * 6 and values[6] == 160
    assert values[6:] == sorted(values[6:], reverse=True) and 100 < values[-1] < 120
    assert out["peak"]["aqi"] == 160 and DATA["series"][6]["aqi"] == 100


def test_correction_is_capped_and_skipped_without_a_station():
    assert calibrate(DATA, {"aqi": 500, "source": "openaq"}, NOW)["series"][6]["aqi"] == 200
    assert calibrate(DATA, {"aqi": 160, "source": "modelled"}, NOW) is DATA
    assert calibrate(DATA, {"aqi": None, "source": "cpcb"}, NOW) is DATA
