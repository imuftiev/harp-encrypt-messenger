"""Database-backed fixed windows shared by all API workers."""

import hashlib
import hmac
import time

from fastapi import HTTPException, Request
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from core.settings.settings import get_settings
from model.mfa import AuthRateLimit


async def limit_attempts(
    session, request: Request, action: str, maximum: int, window: int = 900, subject: str | None = None,
) -> None:
    now = int(time.time())
    expires = (now // window + 1) * window
    address = subject if subject is not None else (request.client.host if request.client else "unknown")
    secret = get_settings().secret_key.get_secret_value().encode()
    key = hmac.new(secret, f"{action}:{address}:{expires}".encode(), hashlib.sha256).hexdigest()
    dialect = session.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert
    statement = insert(AuthRateLimit).values(key=key, expires=expires, hits=1)
    statement = statement.on_conflict_do_update(
        index_elements=[AuthRateLimit.key],
        set_={"hits": AuthRateLimit.hits + 1},
    ).returning(AuthRateLimit.hits)
    hits = (await session.execute(statement)).scalar_one()
    await session.execute(delete(AuthRateLimit).where(AuthRateLimit.expires < now - window))
    await session.commit()
    if hits > maximum:
        raise HTTPException(429, "Too many attempts", headers={"Retry-After": str(expires - now)})
