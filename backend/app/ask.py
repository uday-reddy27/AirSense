"""'Ask AirSense': answers simple questions from the app's own data. This is
rule-based parsing, not a language model, and it says when it cannot answer."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from .aqi import category
from .insights import advise

PROFILE_WORDS = {
    "asthma": r"asthma|breathing|lungs?", "child": r"child|children|kids?|baby",
    "elderly": r"elderly|senior|grand(?:ma|pa|parents?)", "runner": r"run(?:ning|ner)?|jog(?:ging)?|cycl\w*|exercise|workout",
}


def find_city(question: str, cities: list[dict]) -> dict | None:
    q = question.lower()
    hits = [c for c in cities if re.search(rf"\b{re.escape(c['city'].lower())}\b", q)]
    return max(hits, key=lambda c: len(c["city"]), default=None)


def profile_of(question: str) -> str:
    q = question.lower()
    return next((name for name, pattern in PROFILE_WORDS.items() if re.search(rf"\b(?:{pattern})\b", q)), "general")


def target_time(question: str, now_ist: datetime) -> datetime | None:
    """A future IST hour mentioned in the question, or None for 'now'."""
    q = question.lower()
    day = now_ist + timedelta(days=1) if "tomorrow" in q else now_ist
    hour = None
    if m := re.search(r"\b(\d{1,2})(?::\d{2})?\s*([ap])\.?m\b", q):
        hour = int(m[1]) % 12 + (12 if m[2] == "p" else 0)
    else:
        hour = next((h for word, h in (("morning", 7), ("afternoon", 14), ("evening", 18), ("tonight", 20), ("night", 21)) if word in q), None)
    if hour is None:
        return day.replace(hour=9, minute=0, second=0, microsecond=0) if "tomorrow" in q else None
    when = day.replace(hour=hour % 24, minute=0, second=0, microsecond=0)
    return when + timedelta(days=1) if when < now_ist - timedelta(hours=1) else when


def answer(question: str, city: dict, forecast: list[dict], now_ist: datetime) -> str:
    profile, when = profile_of(question), target_time(question, now_ist)
    aqi, lead = city.get("aqi"), (f"{city['city']} is at AQI {city.get('aqi')}" + (" (24-hour figure)" if city.get("source") == "cpcb" else ""))
    if when:
        stamp = when.strftime("%Y-%m-%dT%H:00")
        point = next((p for p in forecast if p["t"] == stamp and p["aqi"] is not None), None)
        if not point:
            return f"I have no forecast for that time in {city['city']}. {lead}."
        aqi = point["aqi"]
        lead = f"The model forecasts AQI {aqi} for {city['city']} around {when.strftime('%-I %p on %a')}"
    if aqi is None:
        return f"I have no current reading for {city['city']}."
    note = " This is a modelled estimate." if city.get("source") == "modelled" and not when else ""
    return f"{lead} ({category(aqi)['label']}). {advise(aqi, profile)['text']}{note}"
