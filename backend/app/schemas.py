"""Response contract for the HTTP API. The frontend client (frontend/src/api.js)
mirrors these shapes; FastAPI publishes them at /api/openapi.json."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Source = Literal["cpcb", "openaq", "modelled", "sample"]


class Category(BaseModel):
    label: str
    color: str
    advice: str


class City(Category):
    id: str
    state: str
    city: str
    lat: float | None
    lon: float | None
    aqi: int | None
    max_aqi: int | None
    dominant: str | None
    station_count: int
    source: Source
    updated: str | None
    pollutants: dict[str, float]
    last_hour: int | None = None
    last_hour_at: str | None = None


class Station(Category):
    state: str
    city: str
    name: str
    source: Source
    lat: float | None
    lon: float | None
    updated: str | None
    readings: dict[str, float]
    aqi: int | None
    dominant: str | None
    last_hour: int | None = None
    last_hour_at: str | None = None


class National(Category):
    aqi: int | None
    basis: Literal["measured", "modelled"] = Field(description="What the national average is computed from")
    cities: int
    measured_cities: int
    modelled_cities: int
    stations: int


class Snapshot(BaseModel):
    source: Literal["cpcb", "modelled", "sample"]
    notice: str | None
    ignored_readings: int
    fetched_at: str
    national: National
    cities: list[City]


class CityDetail(BaseModel):
    city: City
    stations: list[Station]
    source: str


class ForecastPoint(BaseModel):
    t: str
    aqi: int | None
    pm25: float | None
    pm10: float | None


class Forecast(BaseModel):
    model_config = ConfigDict(extra="allow")
    model: str
    series: list[ForecastPoint]


class HistoryPoint(BaseModel):
    t: str
    aqi: int


class HistorySummary(BaseModel):
    last_24h: int | None
    week_ago_24h: int | None
    change: int | None


class History(BaseModel):
    city: str
    series: list[HistoryPoint]
    summary: HistorySummary


class Nearest(BaseModel):
    city: City
    distance_km: float = Field(description="Great-circle distance from the given point")


class Health(BaseModel):
    status: Literal["ok"]
    snapshot_age_s: float | None
    reading_age_s: float | None
    live: bool
    openaq: bool
    last_error: str | None
    source: str | None
    notice: str | None
    version: str
    openaq_units: dict[str, float]
    last_hour_stations: int
    last_hour_error: str | None


class ErrorBody(BaseModel):
    detail: str
