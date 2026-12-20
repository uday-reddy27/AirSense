"""Fallback when the CPCB feed is unreachable: modelled air quality for major
Indian cities from Open-Meteo (CAMS). Rows are shaped like CPCB rows so the
same snapshot builder, AQI maths and UI are reused. Always labelled as
``source: "modelled"`` -- these are model estimates, not station readings."""

from __future__ import annotations

import asyncio
from datetime import datetime

import httpx

from .cpcb import IST, build_snapshot

URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
CURRENT = "pm2_5,pm10,nitrogen_dioxide,sulphur_dioxide,carbon_monoxide,ozone"
BATCH = 30

# (city, state, lat, lon)
CITIES: list[tuple[str, str, float, float]] = [
    ("Delhi", "Delhi", 28.6139, 77.2090), ("Mumbai", "Maharashtra", 19.0760, 72.8777),
    ("Pune", "Maharashtra", 18.5204, 73.8567), ("Nagpur", "Maharashtra", 21.1458, 79.0882),
    ("Nashik", "Maharashtra", 19.9975, 73.7898), ("Bengaluru", "Karnataka", 12.9716, 77.5946),
    ("Mysuru", "Karnataka", 12.2958, 76.6394), ("Chennai", "Tamil Nadu", 13.0827, 80.2707),
    ("Coimbatore", "Tamil Nadu", 11.0168, 76.9558), ("Madurai", "Tamil Nadu", 9.9252, 78.1198),
    ("Hyderabad", "Telangana", 17.3850, 78.4867), ("Visakhapatnam", "Andhra Pradesh", 17.6868, 83.2185),
    ("Vijayawada", "Andhra Pradesh", 16.5062, 80.6480), ("Kolkata", "West Bengal", 22.5726, 88.3639),
    ("Howrah", "West Bengal", 22.5958, 88.2636), ("Siliguri", "West Bengal", 26.7271, 88.3953),
    ("Durgapur", "West Bengal", 23.5204, 87.3119), ("Ahmedabad", "Gujarat", 23.0225, 72.5714),
    ("Surat", "Gujarat", 21.1702, 72.8311), ("Vadodara", "Gujarat", 22.3072, 73.1812),
    ("Rajkot", "Gujarat", 22.3039, 70.8022), ("Gandhinagar", "Gujarat", 23.2156, 72.6369),
    ("Jaipur", "Rajasthan", 26.9124, 75.7873), ("Jodhpur", "Rajasthan", 26.2389, 73.0243),
    ("Kota", "Rajasthan", 25.2138, 75.8648), ("Alwar", "Rajasthan", 27.5530, 76.6346),
    ("Udaipur", "Rajasthan", 24.5854, 73.7125), ("Lucknow", "Uttar Pradesh", 26.8467, 80.9462),
    ("Kanpur", "Uttar Pradesh", 26.4499, 80.3319), ("Varanasi", "Uttar Pradesh", 25.3176, 82.9739),
    ("Agra", "Uttar Pradesh", 27.1767, 78.0081), ("Noida", "Uttar Pradesh", 28.5355, 77.3910),
    ("Ghaziabad", "Uttar Pradesh", 28.6692, 77.4538), ("Meerut", "Uttar Pradesh", 28.9845, 77.7064),
    ("Prayagraj", "Uttar Pradesh", 25.4358, 81.8463), ("Patna", "Bihar", 25.5941, 85.1376),
    ("Gaya", "Bihar", 24.7914, 85.0002), ("Muzaffarpur", "Bihar", 26.1209, 85.3647),
    ("Bhopal", "Madhya Pradesh", 23.2599, 77.4126), ("Indore", "Madhya Pradesh", 22.7196, 75.8577),
    ("Gwalior", "Madhya Pradesh", 26.2183, 78.1828), ("Jabalpur", "Madhya Pradesh", 23.1815, 79.9864),
    ("Chandigarh", "Chandigarh", 30.7333, 76.7794), ("Ludhiana", "Punjab", 30.9010, 75.8573),
    ("Amritsar", "Punjab", 31.6340, 74.8723), ("Jalandhar", "Punjab", 31.3260, 75.5762),
    ("Gurugram", "Haryana", 28.4595, 77.0266), ("Faridabad", "Haryana", 28.4089, 77.3178),
    ("Dehradun", "Uttarakhand", 30.3165, 78.0322), ("Shimla", "Himachal Pradesh", 31.1048, 77.1734),
    ("Srinagar", "Jammu and Kashmir", 34.0837, 74.7973), ("Ranchi", "Jharkhand", 23.3441, 85.3096),
    ("Raipur", "Chhattisgarh", 21.2514, 81.6296), ("Bhubaneswar", "Odisha", 20.2961, 85.8245),
    ("Guwahati", "Assam", 26.1445, 91.7362), ("Shillong", "Meghalaya", 25.5788, 91.8933),
    ("Imphal", "Manipur", 24.8170, 93.9368), ("Aizawl", "Mizoram", 23.7271, 92.7176),
    ("Thiruvananthapuram", "Kerala", 8.5241, 76.9366), ("Kochi", "Kerala", 9.9312, 76.2673),
    ("Panaji", "Goa", 15.4909, 73.8278),
]

# Open-Meteo variable -> CPCB pollutant id used by the snapshot builder
_FIELDS = {
    "pm2_5": "PM2.5", "pm10": "PM10", "nitrogen_dioxide": "NO2",
    "sulphur_dioxide": "SO2", "carbon_monoxide": "CO", "ozone": "OZONE",
}


def to_records(batch: list[tuple[str, str, float, float]], payload) -> list[dict]:
    """Open-Meteo returns a list for several locations (a dict for one)."""
    items = payload if isinstance(payload, list) else [payload]
    rows: list[dict] = []
    for (city, state, lat, lon), item in zip(batch, items):
        cur = (item or {}).get("current") or {}
        try:
            stamp = datetime.fromisoformat(cur["time"]).strftime("%d-%m-%Y %H:%M:%S")
        except (KeyError, ValueError, TypeError):
            stamp = datetime.now(IST).strftime("%d-%m-%Y %H:00:00")
        for field, pid in _FIELDS.items():
            value = cur.get(field)
            if value is None:
                continue
            if field == "carbon_monoxide":
                value = value / 1000.0  # ug/m3 -> mg/m3
            rows.append({
                "state": state, "city": city, "station": f"{city} (modelled grid)",
                "last_update": stamp, "pollutant_id": pid, "avg_value": f"{value:.2f}",
                "latitude": str(lat), "longitude": str(lon), "_src": "modelled",
            })
    return rows


async def fetch_rows(cities: list[tuple[str, str, float, float]]) -> list[dict]:
    batches = [cities[i:i + BATCH] for i in range(0, len(cities), BATCH)]
    async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=10.0)) as client:

        async def one(batch):
            r = await client.get(URL, params={
                "latitude": ",".join(str(c[2]) for c in batch),
                "longitude": ",".join(str(c[3]) for c in batch),
                "current": CURRENT, "timezone": "Asia/Kolkata",
            })
            r.raise_for_status()
            return to_records(batch, r.json())

        results = await asyncio.gather(*(one(b) for b in batches), return_exceptions=True)
    rows = [row for res in results if not isinstance(res, BaseException) for row in res]
    if not rows:
        first = next((r for r in results if isinstance(r, BaseException)), RuntimeError("no modelled data"))
        raise first
    return rows


async def fetch_missing(exclude: set[str]) -> list[dict]:
    """Modelled rows for every listed city whose (lower-case) name is not in ``exclude``."""
    todo = [c for c in CITIES if c[0].lower() not in exclude]
    return await fetch_rows(todo) if todo else []


async def fetch_modelled(reason: str) -> dict:
    rows = await fetch_rows(CITIES)
    notice = (f"Live CPCB readings could not be fetched by the server ({reason}). "
              "Showing modelled estimates (Open-Meteo CAMS), not station measurements.")
    return build_snapshot(rows, source="modelled", notice=notice)
