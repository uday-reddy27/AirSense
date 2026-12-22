"""India National AQI (CPCB) calculation.

Sub-index breakpoints follow the CPCB National Air Quality Index method.
Concentrations are in ug/m3, except CO which is in mg/m3.

The live feed reports hourly values, so the result here is an *instant* AQI
estimate. The official CPCB bulletin averages PM over 24 hours and O3/CO over
8 hours, so figures can differ slightly from the bulletin.
"""

from __future__ import annotations

# Pollutant -> list of (conc_low, conc_high, index_low, index_high)
BREAKPOINTS: dict[str, list[tuple[float, float, int, int]]] = {
    "PM2.5": [(0, 30, 0, 50), (30, 60, 51, 100), (60, 90, 101, 200), (90, 120, 201, 300), (120, 250, 301, 400), (250, 380, 401, 500)],
    "PM10": [(0, 50, 0, 50), (50, 100, 51, 100), (100, 250, 101, 200), (250, 350, 201, 300), (350, 430, 301, 400), (430, 600, 401, 500)],
    "NO2": [(0, 40, 0, 50), (40, 80, 51, 100), (80, 180, 101, 200), (180, 280, 201, 300), (280, 400, 301, 400), (400, 800, 401, 500)],
    "OZONE": [(0, 50, 0, 50), (50, 100, 51, 100), (100, 168, 101, 200), (168, 208, 201, 300), (208, 748, 301, 400), (748, 1000, 401, 500)],
    "CO": [(0, 1, 0, 50), (1, 2, 51, 100), (2, 10, 101, 200), (10, 17, 201, 300), (17, 34, 301, 400), (34, 50, 401, 500)],
    "SO2": [(0, 40, 0, 50), (40, 80, 51, 100), (80, 380, 101, 200), (380, 800, 201, 300), (800, 1600, 301, 400), (1600, 2400, 401, 500)],
    "NH3": [(0, 200, 0, 50), (200, 400, 51, 100), (400, 800, 101, 200), (800, 1200, 201, 300), (1200, 1800, 301, 400), (1800, 2400, 401, 500)],
}

# Names used by the data.gov.in feed -> canonical keys
ALIASES = {
    "PM2.5": "PM2.5", "PM25": "PM2.5", "PM2_5": "PM2.5",
    "PM10": "PM10",
    "NO2": "NO2",
    "SO2": "SO2",
    "CO": "CO",
    "OZONE": "OZONE", "O3": "OZONE",
    "NH3": "NH3",
}

DISPLAY = {"PM2.5": "PM2.5", "PM10": "PM10", "NO2": "NO₂", "SO2": "SO₂", "CO": "CO", "OZONE": "O₃", "NH3": "NH₃"}

# Readings above these are not physically plausible for outdoor air (ug/m3, CO in
# mg/m3). Some state-board stations publish values like CO = 30-50, which is a
# unit or sensor error and would otherwise pin a whole city at AQI 500.
MAX_PLAUSIBLE = {"PM2.5": 1500, "PM10": 3000, "NO2": 2000, "SO2": 2000, "CO": 20, "OZONE": 1000, "NH3": 5000}

CATEGORIES = [
    (50, "Good", "#2fd27a"),
    (100, "Satisfactory", "#a6d93f"),
    (200, "Moderate", "#f5c518"),
    (300, "Poor", "#ff8a1f"),
    (400, "Very Poor", "#f0384a"),
    (500, "Severe", "#a1264f"),
]

ADVICE = {
    "Good": "Air is clean. Great day for outdoor activity.",
    "Satisfactory": "Fine for most people. Very sensitive people may notice minor discomfort.",
    "Moderate": "People with asthma or heart disease should reduce long outdoor exertion.",
    "Poor": "Avoid prolonged outdoor exertion. Consider an N95 mask outdoors.",
    "Very Poor": "Stay indoors where possible, wear an N95 outside, and keep windows closed.",
    "Severe": "Health emergency. Avoid going outside and use an air purifier indoors.",
}


def canonical(pollutant: str | None) -> str | None:
    if not pollutant:
        return None
    return ALIASES.get(pollutant.strip().upper().replace(" ", ""))


def sub_index(pollutant: str, value: float) -> int | None:
    """CPCB sub-index for one pollutant, or None if not computable."""
    table = BREAKPOINTS.get(pollutant)
    if table is None or value is None or value < 0:
        return None
    for c_lo, c_hi, i_lo, i_hi in table:
        if value <= c_hi:
            return round((i_hi - i_lo) / (c_hi - c_lo) * (value - c_lo) + i_lo)
    return 500


def concentration(pollutant: str, index: float) -> float | None:
    """Inverse of sub_index. The data.gov.in feed publishes each pollutant's AQI
    sub-index (0-500), not its concentration, so we convert back."""
    table = BREAKPOINTS.get(pollutant)
    if table is None or index is None or not 0 <= index <= 500:
        return None
    for c_lo, c_hi, i_lo, i_hi in table:
        if index <= i_hi:
            if i_lo and index <= i_lo:
                return c_lo + 0.001  # first value inside this band
            return round(c_lo + (index - i_lo) / (i_hi - i_lo) * (c_hi - c_lo), 3)
    return None


def category(aqi: int | None) -> dict:
    if aqi is None:
        return {"label": "No data", "color": "#64748b", "advice": "No recent reading is available."}
    for limit, label, color in CATEGORIES:
        if aqi <= limit:
            return {"label": label, "color": color, "advice": ADVICE[label]}
    label, color = CATEGORIES[-1][1], CATEGORIES[-1][2]
    return {"label": label, "color": color, "advice": ADVICE[label]}


def compute_aqi(readings: dict[str, float]) -> dict | None:
    """Overall AQI from {canonical pollutant: concentration}.

    CPCB rule: at least three pollutants, and one of them PM2.5 or PM10.
    Overall AQI is the maximum sub-index; that pollutant is 'dominant'.
    """
    subs = {}
    for name, value in readings.items():
        idx = sub_index(name, value)
        if idx is not None:
            subs[name] = idx
    if len(subs) < 3 or not ({"PM2.5", "PM10"} & subs.keys()):
        return None
    dominant = max(subs, key=subs.get)
    value = subs[dominant]
    return {"aqi": value, "dominant": dominant, "sub_indices": subs, **category(value)}
