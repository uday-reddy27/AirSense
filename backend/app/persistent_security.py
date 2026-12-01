"""Cloud session capacity enforcement and explicit schema initialization."""
import secrets

from sqlalchemy import delete, func, insert, select, text

from .security_store import (
    PostgreSQLSecurityStore, auth_sessions, hash_token, interval,
    SESSION_TTL_SECONDS,
)

MAX_CLOUD_SESSIONS = 128
SESSION_CAPACITY_LOCK = 73135020261306


class CappedPostgreSQLSecurityStore(PostgreSQLSecurityStore):
    """All cloud session creators must use this class to enforce the cap."""

    def create_session(self, ttl_seconds=SESSION_TTL_SECONDS):
        if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= SESSION_TTL_SECONDS:
            raise ValueError("Invalid session lifetime")
        token = secrets.token_urlsafe(32)
        with self.engine.begin() as connection:
            # A new snapshot after waiting for the lock sees previous inserts.
            connection.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
            connection.execute(text("SET LOCAL lock_timeout = '3s'"))
            connection.execute(text("SET LOCAL statement_timeout = '5s'"))
            connection.execute(text("SELECT pg_advisory_xact_lock(:key)"),
                               {"key": SESSION_CAPACITY_LOCK})
            now = func.statement_timestamp()
            connection.execute(delete(auth_sessions).where(auth_sessions.c.expires_at <= now))
            count = connection.execute(select(func.count()).select_from(auth_sessions)).scalar_one()
            if count >= MAX_CLOUD_SESSIONS:
                return None
            connection.execute(insert(auth_sessions).values(
                token_hash=hash_token(token), created_at=now,
                expires_at=now + interval(ttl_seconds),
            ))
        return token


def main():
    # Explicit schema migration, not performed during request handling or app import.
    from . import database as db
    if not db.CLOUD_MODE or db.DATABASE_BACKEND != "postgresql":
        raise RuntimeError("Cloud PostgreSQL configuration is required")
    try:
        store = CappedPostgreSQLSecurityStore(db.engine)
        store.initialize()
        store.health()
        print("Persistent security schema ready.")
    finally:
        db.engine.dispose()


if __name__ == "__main__":
    main()
