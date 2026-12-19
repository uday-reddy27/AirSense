from app.aqi import category, compute_aqi, sub_index


def test_sub_index_breakpoint_edges():
    assert sub_index("PM2.5", 0) == 0
    assert sub_index("PM2.5", 30) == 50
    assert sub_index("PM2.5", 60) == 100
    assert sub_index("PM2.5", 90) == 200
    assert sub_index("PM10", 100) == 100
    assert sub_index("CO", 2) == 100


def test_sub_index_interpolates_and_caps():
    assert sub_index("PM2.5", 45) == 76  # (100-51)/(60-30)*(45-30)+51 = 75.5 -> 76
    assert sub_index("PM2.5", 9999) == 500
    assert sub_index("PM2.5", -1) is None
    assert sub_index("XYZ", 5) is None


def test_overall_is_max_subindex_with_dominant():
    out = compute_aqi({"PM2.5": 150, "PM10": 80, "NO2": 30, "CO": 0.5})
    assert out["dominant"] == "PM2.5"
    assert out["aqi"] == out["sub_indices"]["PM2.5"] > out["sub_indices"]["PM10"]
    assert out["label"] in {"Very Poor", "Poor"}


def test_requires_three_pollutants_and_a_particulate():
    assert compute_aqi({"PM2.5": 50, "NO2": 20}) is None
    assert compute_aqi({"NO2": 20, "SO2": 5, "CO": 1}) is None
    assert compute_aqi({"PM10": 60, "NO2": 20, "SO2": 5}) is not None


def test_categories():
    assert category(0)["label"] == "Good"
    assert category(50)["label"] == "Good"
    assert category(51)["label"] == "Satisfactory"
    assert category(250)["label"] == "Poor"
    assert category(500)["label"] == "Severe"
    assert category(None)["label"] == "No data"
