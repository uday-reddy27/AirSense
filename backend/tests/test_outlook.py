from app.forecast import station_outlook

SERIES = [{"t": f"2026-12-{20 + h // 24:02d}T{h % 24:02d}:00", "aqi": 100 if h < 48 else 200} for h in range(96)]
CITY = {"aqi": 60, "source": "cpcb"}


def test_one_hour_ahead_stays_close_to_the_reading():
    out = station_outlook({"series": SERIES}, CITY, SERIES[47]["t"])
    assert out[0]["aqi"] == 60
    assert abs(out[1]["aqi"] - 60) <= 2


def test_follows_half_of_the_models_daily_change():
    out = station_outlook({"series": SERIES}, CITY, SERIES[47]["t"])
    assert out[24]["aqi"] == 90  # model's day average doubles; half of that is applied


def test_nothing_for_modelled_cities_or_short_history():
    assert station_outlook({"series": SERIES}, {"aqi": 60, "source": "modelled"}, SERIES[47]["t"]) == []
    assert station_outlook({"series": SERIES}, CITY, SERIES[3]["t"]) == []
