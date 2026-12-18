"""Offline sample data in the exact shape of the CPCB feed.

Used ONLY when DATA_GOV_API_KEY is not set, so the app can be demoed and
tested. The API labels it ``source: "sample"`` and the UI shows a banner.
These are illustrative numbers, not measurements.
"""

from __future__ import annotations

import math
from datetime import datetime

from .cpcb import IST

# state, city, [stations], (PM2.5, PM10, NO2, SO2, CO mg/m3, O3)
_CITIES = [
    ("Delhi", "Delhi", ["Anand Vihar", "RK Puram", "ITO"], (148, 262, 62, 14, 1.9, 38)),
    ("Uttar Pradesh", "Noida", ["Sector 62", "Sector 125"], (132, 240, 55, 12, 1.6, 40)),
    ("Uttar Pradesh", "Lucknow", ["Talkatora", "Lalbagh"], (96, 188, 41, 10, 1.3, 35)),
    ("Maharashtra", "Mumbai", ["Bandra", "Worli"], (58, 112, 34, 9, 0.9, 44)),
    ("Maharashtra", "Pune", ["Karve Road"], (44, 94, 28, 8, 0.7, 41)),
    ("Karnataka", "Bengaluru", ["BTM Layout", "Silk Board"], (31, 68, 29, 7, 0.6, 37)),
    ("Tamil Nadu", "Chennai", ["Manali", "Alandur"], (36, 74, 26, 8, 0.8, 33)),
    ("West Bengal", "Kolkata", ["Ballygunge", "Jadavpur"], (82, 150, 38, 11, 1.1, 36)),
    ("Telangana", "Hyderabad", ["Zoo Park", "Sanathnagar"], (49, 98, 30, 9, 0.8, 39)),
    ("Rajasthan", "Jaipur", ["Adarsh Nagar"], (72, 156, 33, 10, 1.0, 42)),
    ("Gujarat", "Ahmedabad", ["Maninagar"], (66, 134, 36, 12, 0.9, 40)),
    ("Bihar", "Patna", ["IGSC Planetarium"], (118, 210, 44, 11, 1.4, 34)),
    ("Kerala", "Thiruvananthapuram", ["Plammoodu"], (22, 48, 18, 5, 0.5, 30)),
    ("Punjab", "Amritsar", ["Golden Temple"], (88, 170, 37, 9, 1.0, 38)),
]


def sample_records() -> list[dict]:
    now = datetime.now(IST)
    swing = 1 + 0.12 * math.sin((now.hour - 8) / 24 * 2 * math.pi)  # gentle daily rhythm
    stamp = now.strftime("%d-%m-%Y %H:00:00")
    out: list[dict] = []
    for si, (state, city, stations, values) in enumerate(_CITIES):
        for ti, station in enumerate(stations):
            drift = 1 + 0.07 * (ti - 0.5) + 0.02 * ((si * 7 + ti * 3) % 5 - 2)
            for pollutant, base in zip(("PM2.5", "PM10", "NO2", "SO2", "CO", "OZONE"), values):
                out.append(
                    {
                        "country": "India", "state": state, "city": city,
                        "station": f"{station}, {city} - Sample", "last_update": stamp,
                        "pollutant_id": pollutant, "pollutant_avg": f"{base * swing * drift:.1f}",
                    }
                )
    return out
