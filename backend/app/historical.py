
import argparse
import getpass
import json
import os
import time

from datetime import date, timedelta
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

from .model import FEATURES, CITIES


# OpenWeather pollutant field mapping
POLLUTANTS = {
    "pm25": "pm2_5",
    "pm10": "pm10",
    "no2": "no2",
    "so2": "so2",
    "co": "co",
    "o3": "o3",
}


# Open-Meteo weather field mapping
WEATHER = {
    "temperature": "temperature_2m",
    "humidity": "relative_humidity_2m",
    "wind_speed": "wind_speed_10m",
    "pressure": "pressure_msl",
}


# Approximate Indian AQI upper category boundaries.
# This is an AQI-style proxy, not an official CPCB calculator.
BREAKS = {
    "pm25": [0, 30, 60, 90, 120, 250],
    "pm10": [0, 50, 100, 250, 350, 430],
    "no2": [0, 40, 80, 180, 280, 400],
    "so2": [0, 40, 80, 380, 800, 1600],
    "co": [0, 1, 2, 10, 17, 34],
    "o3": [0, 50, 100, 168, 208, 748],
}

INDEX = np.array(
    [0, 50, 100, 200, 300, 400],
    dtype=float
)


# Calculate approximate AQI using rolling pollutant averages
def proxy(frame):

    if (
        not isinstance(frame.index, pd.DatetimeIndex)
        or not frame.index.is_unique
        or not frame.index.is_monotonic_increasing
        or (
            len(frame) > 1
            and not (
                frame.index.to_series().diff().dropna()
                == pd.Timedelta(hours=1)
            ).all()
        )
    ):
        raise ValueError("Expected a regular hourly index")

    sub_indices = {}

    for name, bounds in BREAKS.items():

        window = 8 if name in ("co", "o3") else 24

        values = (
            frame[name]
            .rolling(window, min_periods=window)
            .mean()
            .to_numpy()
        )

        # Convert CO from micrograms to milligrams
        # only for AQI proxy calculation.
        if name == "co":
            values = values / 1000

        sub_index = np.interp(
            values,
            bounds,
            INDEX
        )

        # Approximate extreme concentrations
        sub_index = np.where(
            values > bounds[-1],
            400 + (
                (values - bounds[-1]) * 100
                / (bounds[-1] - bounds[-2])
            ),
            sub_index
        )

        sub_indices[name] = np.clip(
            sub_index, 0, 500
        )

    return pd.DataFrame(
        sub_indices,
        index=frame.index
    ).max(axis=1, skipna=False)


# HTTP request with retry handling
def fetch(client, url, params, provider):

    for attempt in range(4):

        try:

            response = client.get(
                url,
                params=params
            )

            status = response.status_code

            if status == 200:
                try:
                    return response.json()
                except ValueError:
                    raise RuntimeError(
                        f"{provider}: invalid JSON"
                    ) from None

            if (
                status not in (429, 500, 502, 503, 504)
                or attempt == 3
            ):
                raise RuntimeError(
                    f"{provider}: HTTP {status}. "
                    "Check access, quota and dates."
                )

        except httpx.RequestError:

            if attempt == 3:
                raise RuntimeError(
                    f"{provider}: network request failed"
                ) from None

        time.sleep(2 ** (attempt + 1))

    raise RuntimeError(
        f"{provider}: request failed"
    )


# Convert OpenWeather response into a DataFrame
def pollution_frame(items):

    rows = []

    for item in items:

        components = item.get("components", {})

        row = {
            "timestamp": pd.to_datetime(
                item["dt"],
                unit="s",
                utc=True
            )
        }

        for key, provider_key in POLLUTANTS.items():
            row[key] = components.get(provider_key)

        rows.append(row)

    if not rows:
        raise ValueError(
            "No pollution records returned"
        )

    df = (
        pd.DataFrame(rows)
        .set_index("timestamp")
        .sort_index()
    )

    if df.index.has_duplicates:
        raise ValueError(
            "Duplicate pollution timestamps"
        )

    if not (
        df.index == df.index.floor("h")
    ).all():
        raise ValueError(
            "Non-hourly-aligned pollution timestamps"
        )

    return (
        df.apply(pd.to_numeric, errors="coerce")
        .where(lambda x: x >= 0)
    )


# Collect historical pollution and weather for a city
def get_city(client, city, key, start, end, cache):

    # Step 1: Retrieve geographic coordinates
    locations = fetch(
        client,
        "https://api.openweathermap.org/geo/1.0/direct",
        {
            "q": city + ",IN",
            "limit": 1,
            "appid": key
        },
        "OpenWeather geocoding"
    )

    if (
        not locations
        or locations[0].get("country") != "IN"
    ):
        raise RuntimeError(
            f"Indian city not found: {city}"
        )

    lat = locations[0]["lat"]
    lon = locations[0]["lon"]

    dates = pd.date_range(
        start,
        end + timedelta(days=1),
        freq="h",
        inclusive="left",
        tz="UTC"
    )

    chunks = []
    day = start

    # Step 2: Download pollution data in seven-day chunks
    while day <= end:

        stop = min(
            day + timedelta(days=7),
            end + timedelta(days=1)
        )

        cache_path = cache / (
            f"{city}_{lat}_{lon}_{day}_{stop}.csv"
        )

        if cache_path.exists():

            pollution = pd.read_csv(
                cache_path,
                index_col="timestamp",
                parse_dates=["timestamp"]
            )

            pollution.index = pd.to_datetime(
                pollution.index,
                utc=True
            )

        else:

            result = fetch(
                client,
                "https://api.openweathermap.org/data/2.5/air_pollution/history",
                {
                    "lat": lat,
                    "lon": lon,
                    "start": int(
                        pd.Timestamp(
                            day, tz="UTC"
                        ).timestamp()
                    ),
                    "end": int(
                        pd.Timestamp(
                            stop, tz="UTC"
                        ).timestamp()
                    ) - 1,
                    "appid": key
                },
                "OpenWeather history"
            )

            pollution = pollution_frame(
                result.get("list", [])
            )

            pollution.index.name = "timestamp"

            pollution.to_csv(cache_path)

            time.sleep(1.2)

        chunks.append(pollution)

        day = stop

    pollution = pd.concat(chunks).sort_index()

    if pollution.index.has_duplicates:
        raise ValueError(
            f"{city}: duplicate timestamps across chunks"
        )

    pollution = pollution.reindex(dates)
    pollution.index.name = "timestamp"

    # Step 3: Retrieve historical weather data
    weather = fetch(
        client,
        "https://archive-api.open-meteo.com/v1/archive",
        {
            "latitude": lat,
            "longitude": lon,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "hourly": ",".join(WEATHER.values()),
            "timezone": "GMT",
            "wind_speed_unit": "ms",
            "models": "era5"
        },
        "Open-Meteo history"
    )

    hourly = weather["hourly"]

    weather_df = pd.DataFrame(
        {
            key: hourly[value]
            for key, value in WEATHER.items()
        },
        index=pd.to_datetime(
            hourly["time"],
            utc=True
        )
    )

    weather_df = weather_df.apply(
        pd.to_numeric,
        errors="coerce"
    )

    if weather_df.index.has_duplicates:
        raise ValueError(
            f"{city}: duplicate weather timestamps"
        )

    # Step 4: Merge weather and pollution data
    df = pollution.join(
        weather_df,
        how="left"
    )

    df["aqi"] = proxy(pollution)
    df["city"] = city

    # Step 5: Remove invalid and incomplete records
    df = (
        df.replace([np.inf, -np.inf], np.nan)
        .dropna(subset=FEATURES + ["aqi"])
    )

    df = df[
        df.humidity.between(0, 100)
        & df.pressure.between(300, 1150)
        & df.temperature.between(-90, 65)
        & df.wind_speed.between(0, 120)
    ]

    coverage = len(df) / len(dates)

    print(
        f"{city}: {len(df):,} usable hourly rows "
        f"({coverage:.1%} coverage)",
        flush=True
    )

    if coverage < 0.75:
        raise RuntimeError(
            f"{city}: insufficient coverage. "
            "Inspect provider history."
        )

    return df.reset_index()[
        ["timestamp", "city", *FEATURES, "aqi"]
    ]


# Main collection pipeline
def main():

    parser = argparse.ArgumentParser(
        description="AirSense historical data collector"
    )

    parser.add_argument(
        "--start",
        type=date.fromisoformat,
        default=date(2025, 1, 1)
    )

    parser.add_argument(
        "--end",
        type=date.fromisoformat,
        default=date(2025, 12, 31)
    )

    parser.add_argument(
        "--cities",
        nargs="+",
        choices=list(CITIES),
        default=list(CITIES)
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/historical_aqi.csv")
    )

    args = parser.parse_args()

    if (
        args.start < date(2020, 11, 27)
        or args.end < args.start
        or args.end >= date.today() - timedelta(days=6)
    ):
        parser.error(
            "Use a valid historical date range ending "
            "at least seven days ago."
        )

    if len(set(args.cities)) != len(args.cities):
        parser.error("Cities must be unique")

    # Retrieve key securely
    key = (
        os.getenv("OPENWEATHER_API_KEY", "").strip()
        or getpass.getpass(
            "OpenWeather API key (hidden): "
        ).strip()
    )

    if not key:
        parser.error("OpenWeather API key is required")

    # Create output and cache directories
    args.output.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    cache = (
        args.output.parent / "pollution_cache"
    )

    cache.mkdir(exist_ok=True)

    frames = []

    with httpx.Client(
        timeout=60,
        follow_redirects=False
    ) as client:

        for city in args.cities:

            print(
                f"Collecting {city} ...",
                flush=True
            )

            city_data = get_city(
                client,
                city,
                key,
                args.start,
                args.end,
                cache
            )

            frames.append(city_data)

    # Combine all city datasets
    df = pd.concat(
        frames,
        ignore_index=True
    ).sort_values(["timestamp", "city"])

    df.to_csv(
        args.output,
        index=False
    )

    metadata = {
        "source": "historical_proxy",
        "pollution": "OpenWeather historical provider estimates",
        "weather": "Open-Meteo ERA5 reanalysis",
        "target": (
            "Six-pollutant AQI-style proxy, "
            "not official CPCB station AQI"
        ),
        "start": str(args.start),
        "end": str(args.end),
        "cities": args.cities,
        "rows": len(df)
    }

    args.output.with_suffix(
        ".metadata.json"
    ).write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8"
    )

    print(
        f"Saved {len(df):,} rows to {args.output}"
    )


if __name__ == "__main__":

    try:
        main()

    except (RuntimeError, ValueError, KeyError) as error:

        raise SystemExit(
            f"Collection failed: {error}"
        ) from None