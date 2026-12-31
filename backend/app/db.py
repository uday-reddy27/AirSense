"""One tiny database layer: Postgres when DATABASE_URL is set (survives
redeploys), otherwise the local SQLite file. SQL uses '?' placeholders."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import tempfile
from pathlib import Path
from typing import Callable, TypeVar

T = TypeVar("T")
_lock = asyncio.Lock()
_ready: set[str] = set()  # databases whose tables were already created by this process
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS hourly (city_id TEXT NOT NULL, hour TEXT NOT NULL, aqi INTEGER NOT NULL, source TEXT, PRIMARY KEY (city_id, hour))",
    "CREATE TABLE IF NOT EXISTS push_subs (endpoint TEXT PRIMARY KEY, sub TEXT NOT NULL, cities TEXT NOT NULL, threshold INTEGER NOT NULL, above TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS safe_watch (endpoint TEXT NOT NULL, city_id TEXT NOT NULL, sub TEXT NOT NULL, max_aqi INTEGER NOT NULL, created TEXT NOT NULL, PRIMARY KEY (endpoint, city_id))",
    "CREATE TABLE IF NOT EXISTS warnings (endpoint TEXT NOT NULL, city_id TEXT NOT NULL, made TEXT NOT NULL, deadline TEXT NOT NULL, threshold INTEGER NOT NULL, hit INTEGER, PRIMARY KEY (endpoint, city_id, made))",
    "CREATE TABLE IF NOT EXISTS quiet (endpoint TEXT PRIMARY KEY, start_hour INTEGER NOT NULL, end_hour INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS forecast_log_v2 (city_id TEXT NOT NULL, made TEXT NOT NULL, lead INTEGER NOT NULL, target TEXT NOT NULL, station_now INTEGER NOT NULL, model INTEGER NOT NULL, adjusted INTEGER NOT NULL, actual INTEGER, PRIMARY KEY (city_id, made, lead))",
)


def persistent() -> bool:
    return bool(os.getenv("DATABASE_URL", "").strip())


def _sqlite_path() -> str:
    return os.getenv("HISTORY_DB", str(Path(__file__).resolve().parents[1] / "data" / "history.sqlite3"))


def _open_sqlite(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path)


class Cursor:
    def __init__(self, con, pg: bool):
        self.con, self.pg = con, pg

    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.pg else sql

    def all(self, sql: str, args: tuple = ()) -> list[tuple]:
        return list(self.con.execute(self._sql(sql), args).fetchall())

    def run(self, sql: str, args: tuple = ()) -> None:
        self.con.execute(self._sql(sql), args)

    def many(self, sql: str, rows: list[tuple]) -> None:
        if rows:
            cur = self.con.cursor()
            cur.executemany(self._sql(sql), rows)


def _execute(fn: Callable[[Cursor], T]) -> T:
    if persistent():
        import psycopg

        url = os.environ["DATABASE_URL"].strip()
        while True:
            fresh = url not in _ready
            try:
                with psycopg.connect(url, connect_timeout=10, prepare_threshold=None) as con:
                    if fresh:  # each statement is a network round trip: do them once
                        for statement in SCHEMA:
                            con.execute(statement)
                        con.commit()
                        _ready.add(url)
                    return fn(Cursor(con, True))
            except psycopg.errors.UndefinedTable:  # tables removed since: create them again
                _ready.discard(url)
                if fresh:
                    raise
    try:
        con = _open_sqlite(_sqlite_path())
    except (OSError, sqlite3.OperationalError):
        con = _open_sqlite(str(Path(tempfile.gettempdir()) / "airsense" / "history.sqlite3"))
    try:
        with con:
            for statement in SCHEMA:
                con.execute(statement)
            return fn(Cursor(con, False))
    finally:
        con.close()


async def run(fn: Callable[[Cursor], T]) -> T:
    async with _lock:
        return await asyncio.to_thread(_execute, fn)


def errors() -> tuple[type[BaseException], ...]:
    out: tuple[type[BaseException], ...] = (OSError, sqlite3.Error)
    if persistent():
        import psycopg

        out += (psycopg.Error,)
    return out
