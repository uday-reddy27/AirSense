"""Real-time AQI from CPCB via data.gov.in, normalised into stations and cities."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import httpx

from . import geo
from .aqi import DISPLAY, MAX_PLAUSIBLE, canonical, category, compute_aqi, concentration

RESOURCE_URL = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
IST = timezone(timedelta(hours=5, minutes=30))
from .cache import redact

log = logging.getLogger("airsense")
CPCB_DEADLINE = float(os.getenv("CPCB_DEADLINE", "45"))  # seconds before falling back
PAGE = 1000
HEADERS = {
    "accept": "application/json",
    "user-agent": "Mozilla/5.0 (compatible; AirSense/2.0; +https://github.com/uday-reddy27/AirSense)",
}
MAX_PAGES = 20  # hard stop so a misbehaving API cannot loop forever


def parse_value(raw) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None  # "NA", "", None
    return value if value >= 0 else None


def parse_time(raw: str | None) -> datetime | None:
    for fmt in ("%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M"):
        try:
            return datetime.strptime(raw or "", fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    try:  # ISO-8601 with an explicit offset, as OpenAQ sends ("2026-12-20T09:00:00Z")
        dt = datetime.fromisoformat((raw or "").replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


TIMEOUT = httpx.Timeout(60.0, connect=15.0)  # data.gov.in can be slow
CONCURRENCY = 4
RETRIES = 3


async def _page(client: httpx.AsyncClient, sem: asyncio.Semaphore, api_key: str, offset: int) -> dict:
    """One page, retried with backoff. Bad keys (401/403) fail immediately."""
    params = {"api-key": api_key, "format": "json", "limit": PAGE, "offset": offset}
    async with sem:
        last: Exception | None = None
        for attempt in range(RETRIES):
            try:
                r = await client.get(RESOURCE_URL, params=params)
                r.raise_for_status()
                return r.json()
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (400, 401, 403):
                    raise
                last = exc
            except (httpx.HTTPError, ValueError) as exc:
                last = exc
            await asyncio.sleep(1.5 * (attempt + 1))
        raise last  # type: ignore[misc]


async def fetch_records(api_key: str) -> list[dict]:
    """All current station rows. The first page must succeed; later pages are
    fetched concurrently and a page that still fails after retries is skipped,
    so a flaky upstream gives partial data instead of none."""
    async with httpx.AsyncClient(timeout=TIMEOUT, headers=HEADERS) as client:
        sem = asyncio.Semaphore(CONCURRENCY)
        first = await _page(client, sem, api_key, 0)
        records = list(first.get("records") or [])
        if len(records) < PAGE:
            return records
        try:
            total = int(first.get("total") or 0)
        except (TypeError, ValueError):
            total = 0
        if total <= 0:  # no total reported: walk pages in order until a short one
            for page in range(1, MAX_PAGES):
                batch = (await _page(client, sem, api_key, page * PAGE)).get("records") or []
                records.extend(batch)
                if len(batch) < PAGE:
                    break
            return records
        pages = min(MAX_PAGES, -(-total // PAGE))
        results = await asyncio.gather(
            *(_page(client, sem, api_key, i * PAGE) for i in range(1, pages)), return_exceptions=True
        )
        for res in results:
            if not isinstance(res, BaseException):
                records.extend(res.get("records") or [])
    return records


def build_snapshot(records: list[dict], source: str = "cpcb", notice: str | None = None) -> dict:
    """Group raw pollutant rows into stations, then roll stations up to cities."""
    grouped: dict[tuple[str, str, str], dict] = {}
    ignored = 0
    for rec in records:
        pollutant = canonical(rec.get("pollutant_id"))
        raw = rec.get("avg_value")  # current schema; older exports call it pollutant_avg
        value = parse_value(raw if raw is not None else rec.get("pollutant_avg"))
        if pollutant is None or value is None:
            continue
        if rec.get("_index"):  # live CPCB rows carry sub-indices
            value = concentration(pollutant, value)
            if value is None:
                ignored += 1
                continue
        if not rec.get("_index") and value > MAX_PLAUSIBLE.get(pollutant, float("inf")):
            ignored += 1  # implausible: unit or sensor error
            continue
        key = (str(rec.get("state", "")).replace("_", " ").strip(), str(rec.get("city", "")).strip(), str(rec.get("station", "")).strip())
        if not key[1]:
            continue
        st = grouped.setdefault(key, {"readings": {}, "updated": None, "lat": None, "lon": None, "src": rec.get("_src", source)})
        st["readings"][pollutant] = value
        stamp = parse_time(rec.get("last_update"))
        if stamp and (st["updated"] is None or stamp > st["updated"]):
            st["updated"] = stamp
        try:
            if rec.get("latitude") not in (None, "", "NA") and st["lat"] is None:
                st["lat"], st["lon"] = float(rec["latitude"]), float(rec["longitude"])
        except (TypeError, ValueError, KeyError):
            pass

    stations = []
    for (state, city, name), st in grouped.items():
        result = compute_aqi(st["readings"])
        stations.append(
            {
                "state": state,
                "city": city,
                "name": name,
                "source": st["src"],
                "lat": st["lat"],
                "lon": st["lon"],
                "updated": st["updated"].isoformat() if st["updated"] else None,
                "readings": {DISPLAY[k]: v for k, v in st["readings"].items()},
                "aqi": result["aqi"] if result else None,
                "dominant": DISPLAY[result["dominant"]] if result else None,
                **(category(result["aqi"]) if result else category(None)),
            }
        )

    by_city: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for s in stations:
        by_city[(s["state"], s["city"])].append(s)

    cities = []
    for (state, city), group in by_city.items():
        scored = [s for s in group if s["aqi"] is not None]
        if scored:
            avg = round(sum(s["aqi"] for s in scored) / len(scored))
            dominant = Counter(s["dominant"] for s in scored).most_common(1)[0][0]
        else:
            avg, dominant = None, None
        sums: dict[str, list[float]] = defaultdict(list)
        for s in group:
            for k, v in s["readings"].items():
                sums[k].append(v)
        coords = geo.lookup(city)
        located = [s for s in group if s["lat"] is not None]
        if located:
            coords = (sum(s["lat"] for s in located) / len(located), sum(s["lon"] for s in located) / len(located))
        updated = max((s["updated"] for s in group if s["updated"]), default=None)
        cities.append(
            {
                "state": state,
                "city": city,
                "id": f"{state}/{city}",
                "lat": coords[0] if coords else None,
                "lon": coords[1] if coords else None,
                "aqi": avg,
                "max_aqi": max((s["aqi"] for s in scored), default=None),
                "dominant": dominant,
                "station_count": len(group),
                "source": "cpcb" if any(s["source"] == "cpcb" for s in group) else ("openaq" if any(s["source"] == "openaq" for s in group) else group[0]["source"]),
                "updated": updated,
                "pollutants": {k: round(sum(v) / len(v), 1) for k, v in sums.items()},
                **category(avg),
            }
        )

    cities.sort(key=lambda c: (c["aqi"] is None, -(c["aqi"] or 0)))
    stations.sort(key=lambda s: (s["aqi"] is None, -(s["aqi"] or 0)))
    scored_cities = [c for c in cities if c["aqi"] is not None]
    # The headline number is a measured average; modelled estimates only stand in when nothing is measured.
    measured = [c for c in scored_cities if c["source"] != "modelled"]
    pool = measured or scored_cities
    national = round(sum(c["aqi"] for c in pool) / len(pool)) if pool else None

    return {
        "source": source,
        "notice": notice,
        "ignored_readings": ignored,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "national": {
            "aqi": national,
            "basis": "measured" if measured else "modelled",
            "cities": len(cities),
            "measured_cities": len(measured),
            "modelled_cities": sum(1 for c in scored_cities if c["source"] == "modelled"),
            "stations": sum(1 for s in stations if s["source"] != "modelled"),
            **category(national),
        },
        "cities": cities,
        "stations": stations,
    }


async def probe(api_key: str) -> str:
    """One-row test request, run alongside the real fetch, so that a failure
    can say whether CPCB is unreachable, slow, or rejecting the key."""
    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0), headers=HEADERS) as client:
            r = await client.get(RESOURCE_URL, params={"api-key": api_key, "format": "json", "limit": 1})
            r.raise_for_status()
            total = r.json().get("total")
        return "test request answered in %.1fs (feed reports %s rows)" % (time.monotonic() - t0, total)
    except Exception as exc:
        return "test request failed after %.0fs: %s" % (time.monotonic() - t0, describe(exc))


def describe(exc: BaseException) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return "API key rejected, HTTP %d" % code if code in (401, 403) else "HTTP %d" % code
    if isinstance(exc, asyncio.TimeoutError):
        return "no complete response within %ds" % CPCB_DEADLINE
    return type(exc).__name__ + (": " + redact(exc) if str(exc) else "")


async def load_snapshot() -> dict:
    """Live CPCB snapshot. If CPCB cannot be reached in time, fall back to
    clearly-labelled modelled estimates; with no API key, labelled sample data."""
    key = os.getenv("DATA_GOV_API_KEY", "").strip()
    if not key:
        from .sample import sample_records

        return build_snapshot(sample_records(), source="sample")
    from . import last_hour  # imports this module, so not at the top

    probing = asyncio.create_task(probe(key))
    hourly = asyncio.create_task(last_hour.fetch())  # alongside, so it adds no wait
    try:
        records = await asyncio.wait_for(fetch_records(key), CPCB_DEADLINE)
        if not records:
            raise RuntimeError("CPCB feed returned no records")
        def has_coords(r: dict) -> bool:
            try:
                float(r["latitude"]), float(r["longitude"])
                return True
            except (KeyError, TypeError, ValueError):
                return False

        cities = {str(r.get("city", "")).strip() for r in records if r.get("city")}
        located = {str(r.get("city", "")).strip() for r in records if has_coords(r)}
        await geo.resolve_many(sorted(cities - located))
        probing.cancel()
        rows = [{**r, "_index": True} for r in records]
        have = {str(r.get("city", "")).strip().lower() for r in records}
        try:  # 2nd measured source (OpenAQ) for cities CPCB does not publish
            from . import openaq
            from .modelled import CITIES

            todo = [(c, st, la, lo) for c, st, la, lo in CITIES if c.lower() not in have]
            extra = await asyncio.wait_for(openaq.fetch_missing(todo, budget=30), 45)
            rows += extra
            have |= {r["city"].lower() for r in extra}
        except Exception as exc:
            log.warning("OpenAQ gap-fill skipped (%s)", describe(exc))
        try:  # whatever is still missing: clearly-marked modelled estimates
            from .modelled import fetch_missing

            rows += await asyncio.wait_for(fetch_missing(have), 20)
        except Exception as exc:
            log.warning("modelled gap-fill skipped (%s)", describe(exc))
        await asyncio.wait({hourly}, timeout=3)  # an extra must not hold up the main figures
        return last_hour.apply(build_snapshot(rows), hourly.result() if hourly.done() else {})
    except Exception as exc:  # incl. timeouts: degrade instead of showing nothing
        try:
            detail = await asyncio.wait_for(probing, 16)
        except BaseException:
            detail = "test request did not finish"
        reason = "%s; %s" % (describe(exc), detail)
        log.warning("CPCB unavailable (%s); using modelled fallback", reason)
        hourly.cancel()
    from .modelled import fetch_modelled

    return await fetch_modelled(reason)
