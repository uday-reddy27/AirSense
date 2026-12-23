"""Per-city reading quality, personal health advice and the best hour to go out."""

from __future__ import annotations

from datetime import datetime, timezone

# AQI above which each group should avoid sustained outdoor activity.
PROFILES = {"general": 200, "asthma": 100, "child": 150, "elderly": 150, "runner": 150}


def confidence(city: dict, stations: list[dict], series: list[dict], now: datetime) -> dict:
    """How much to trust a city's number, with plain-language reasons."""
    if city.get("source") == "modelled":
        return {"level": "low", "reasons": ["Modelled estimate, no monitoring station."]}
    reasons = []
    scored = [s["aqi"] for s in stations if s.get("aqi") is not None]
    if len(scored) <= 1:
        reasons.append("Only one station reports here.")
    elif max(scored) - min(scored) >= 150:
        reasons.append("Stations in this city disagree widely.")
    try:
        age_h = (now - datetime.fromisoformat(city["updated"])).total_seconds() / 3600
        if age_h > 3:
            reasons.append(f"Last reading is {age_h:.0f} hours old.")
    except (KeyError, TypeError, ValueError):
        reasons.append("Reading time is unknown.")
    recent = [p["aqi"] for p in series[-6:]]
    if len(recent) == 6 and len(set(recent)) == 1:
        reasons.append("Value unchanged for 6 hours; a sensor may be stuck.")
    if city.get("aqi") == 500:
        reasons.append("Reading is at the top of the scale.")
    level = "high" if not reasons else "medium" if len(reasons) == 1 else "low"
    return {"level": level, "reasons": reasons}


def change_since(series: list[dict], aqi: int | None, now: datetime) -> int | None:
    """Difference from the most recent stored hour before the current one."""
    current = now.strftime("%Y-%m-%dT%H:00:00Z")
    earlier = [p for p in series if p["t"] < current]
    if aqi is None or not earlier:
        return None
    last = datetime.fromisoformat(earlier[-1]["t"].replace("Z", "+00:00"))
    return aqi - earlier[-1]["aqi"] if (now - last).total_seconds() <= 3 * 3600 else None


def advise(aqi: int | None, profile: str) -> dict:
    limit = PROFILES.get(profile, PROFILES["general"])
    if aqi is None:
        return {"ok": None, "text": "No current reading, so no advice can be given."}
    if aqi <= limit * 0.6:
        return {"ok": True, "text": "Fine for outdoor activity."}
    if aqi <= limit:
        return {"ok": True, "text": "Okay, but keep hard exercise short and notice any symptoms."}
    return {"ok": False, "text": "Better to stay indoors or keep it light today."}


def best_hours(forecast: list[dict], now_ist: datetime, count: int = 3) -> list[dict]:
    """Cleanest waking hours (6am-9pm IST) in the next 24 h. Forecast times are local IST."""
    start = now_ist.strftime("%Y-%m-%dT%H:00")
    ahead = [p for p in forecast if p["t"] >= start and p["aqi"] is not None][:24]
    waking = [p for p in ahead if 6 <= int(p["t"][11:13]) <= 21]
    return [{"t": p["t"], "aqi": p["aqi"]} for p in sorted(waking, key=lambda p: (p["aqi"], p["t"]))[:count]]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
