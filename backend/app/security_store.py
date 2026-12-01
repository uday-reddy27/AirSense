import hashlib
import json
import re
import secrets

from datetime import timedelta

from sqlalchemy import (
    MetaData,
    Table,
    Column,
    String,
    Integer,
    DateTime,
    Interval,
    CheckConstraint,
    select,
    delete,
    insert,
    func,
    case,
    or_,
    literal,
    text
)

from sqlalchemy.dialects.postgresql import (
    insert as pg_insert
)


# ==================================================
# 1. SECURITY CONFIGURATION
# ==================================================

SESSION_TTL_SECONDS = 8 * 60 * 60

SCHEMA_LOCK_ID = 73135020261305

TOKEN_PATTERN = re.compile(
    r"[A-Za-z0-9_-]{43}"
)

metadata = MetaData()


# ==================================================
# 2. PERSISTENT SESSION TABLE
# ==================================================

auth_sessions = Table(
    "auth_sessions",
    metadata,

    Column(
        "token_hash",
        String(64),
        primary_key=True
    ),

    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False
    ),

    Column(
        "expires_at",
        DateTime(timezone=True),
        nullable=False,
        index=True
    ),

    CheckConstraint(
        "expires_at > created_at",
        name="ck_auth_session_expiration"
    )
)


# ==================================================
# 3. DISTRIBUTED RATE LIMIT TABLE
# ==================================================

auth_rate_limits = Table(
    "auth_rate_limits",
    metadata,

    Column(
        "bucket_key",
        String(64),
        primary_key=True
    ),

    Column(
        "request_count",
        Integer,
        nullable=False
    ),

    Column(
        "expires_at",
        DateTime(timezone=True),
        nullable=False,
        index=True
    ),

    CheckConstraint(
        "request_count >= 1",
        name="ck_auth_rate_limit_count"
    )
)


# ==================================================
# 4. TOKEN HASHING
# ==================================================

def hash_token(token):

    if not isinstance(token, str):
        return None

    if TOKEN_PATTERN.fullmatch(token) is None:
        return None

    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def hash_bucket(scope, subject):

    if not isinstance(scope, str):
        raise ValueError("Invalid rate limit scope")

    if not isinstance(subject, str):
        raise ValueError("Invalid rate limit subject")

    if not scope or len(scope) > 64:
        raise ValueError("Invalid rate limit scope")

    if not subject or len(subject) > 256:
        raise ValueError("Invalid rate limit subject")

    value = json.dumps(
        [scope, subject],
        separators=(",", ":")
    )

    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


def interval(seconds):

    return literal(
        timedelta(seconds=seconds),
        type_=Interval()
    )


# ==================================================
# 5. POSTGRESQL SECURITY STORE
# ==================================================

class PostgreSQLSecurityStore:

    def __init__(self, engine):

        if engine.dialect.name != "postgresql":

            raise RuntimeError(
                "Persistent security requires PostgreSQL"
            )

        self.engine = engine


    # ----------------------------------------------
    # Database schema initialization
    # ----------------------------------------------

    def initialize(self):

        with self.engine.begin() as connection:

            connection.execute(
                text(
                    "SELECT pg_advisory_xact_lock(:key)"
                ),
                {"key": SCHEMA_LOCK_ID}
            )

            metadata.create_all(
                connection,
                checkfirst=True
            )


    # ----------------------------------------------
    # Create a secure authentication session
    # ----------------------------------------------

    def create_session(
        self,
        ttl_seconds=SESSION_TTL_SECONDS
    ):

        if (
            type(ttl_seconds) is not int
            or not 1 <= ttl_seconds <= SESSION_TTL_SECONDS
        ):

            raise ValueError(
                "Invalid session lifetime"
            )

        token = secrets.token_urlsafe(32)

        token_hash = hash_token(token)

        now = func.statement_timestamp()

        statement = insert(
            auth_sessions
        ).values(

            token_hash=token_hash,

            created_at=now,

            expires_at=(
                now + interval(ttl_seconds)
            )
        )

        with self.engine.begin() as connection:

            connection.execute(statement)

        # Only the caller receives the raw token.
        # PostgreSQL stores its hash.

        return token


    # ----------------------------------------------
    # Verify an authentication session
    # ----------------------------------------------

    def is_valid(self, token):

        token_hash = hash_token(token)

        if token_hash is None:
            return False

        statement = select(
            auth_sessions.c.token_hash
        ).where(

            auth_sessions.c.token_hash == token_hash,

            auth_sessions.c.expires_at
            > func.statement_timestamp()
        )

        with self.engine.connect() as connection:

            result = connection.execute(
                statement
            ).scalar_one_or_none()

        return result is not None


    # ----------------------------------------------
    # Revoke an authentication session
    # ----------------------------------------------

    def revoke_session(self, token):

        token_hash = hash_token(token)

        if token_hash is None:
            return False

        statement = delete(
            auth_sessions
        ).where(

            auth_sessions.c.token_hash == token_hash

        ).returning(

            auth_sessions.c.token_hash
        )

        with self.engine.begin() as connection:

            result = connection.execute(
                statement
            ).scalar_one_or_none()

        return result is not None


    # ----------------------------------------------
    # Revoke all authentication sessions
    # ----------------------------------------------

    def revoke_all_sessions(self):

        with self.engine.begin() as connection:

            result = connection.execute(
                delete(auth_sessions)
            )

            return result.rowcount


    # ----------------------------------------------
    # Distributed rate limiting
    # ----------------------------------------------

    def allow_request(
        self,
        scope,
        subject,
        limit,
        window_seconds=60
    ):

        if (
            type(limit) is not int
            or not 1 <= limit <= 1000000
        ):

            raise ValueError(
                "Invalid rate limit"
            )

        if (
            type(window_seconds) is not int
            or not 1 <= window_seconds <= 86400
        ):

            raise ValueError(
                "Invalid rate limit window"
            )

        bucket_key = hash_bucket(
            scope,
            subject
        )

        now = func.statement_timestamp()

        statement = pg_insert(
            auth_rate_limits
        ).values(

            bucket_key=bucket_key,

            request_count=1,

            expires_at=(
                now + interval(window_seconds)
            )
        )

        expired = (
            auth_rate_limits.c.expires_at <= now
        )

        statement = statement.on_conflict_do_update(

            index_elements=[
                auth_rate_limits.c.bucket_key
            ],

            set_={

                "request_count": case(

                    (expired, 1),

                    else_=(
                        auth_rate_limits.c.request_count + 1
                    )
                ),

                "expires_at": case(

                    (
                        expired,
                        statement.excluded.expires_at
                    ),

                    else_=(
                        auth_rate_limits.c.expires_at
                    )
                )
            },

            where=or_(

                expired,

                auth_rate_limits.c.request_count < limit
            )

        ).returning(

            auth_rate_limits.c.request_count
        )

        with self.engine.begin() as connection:

            result = connection.execute(
                statement
            ).scalar_one_or_none()

        return result is not None


    # ----------------------------------------------
    # Delete expired security records
    # ----------------------------------------------

    def cleanup(self):

        now = func.statement_timestamp()

        with self.engine.begin() as connection:

            sessions = connection.execute(

                delete(auth_sessions).where(

                    auth_sessions.c.expires_at <= now
                )
            )

            rate_limits = connection.execute(

                delete(auth_rate_limits).where(

                    auth_rate_limits.c.expires_at <= now
                )
            )

            return {

                "expired_sessions": sessions.rowcount,

                "expired_rate_limits": rate_limits.rowcount
            }


    # ----------------------------------------------
    # Security database health check
    # ----------------------------------------------

    def health(self):

        with self.engine.connect() as connection:

            connection.execute(
                text("SELECT 1")
            )

            connection.execute(

                select(
                    auth_sessions.c.token_hash
                ).limit(1)
            )

            connection.execute(

                select(
                    auth_rate_limits.c.bucket_key
                ).limit(1)
            )

        return {
            "status": "ok",
            "backend": "postgresql",
            "persistent_sessions": True,
            "distributed_rate_limits": True
        }