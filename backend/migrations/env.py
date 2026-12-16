import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from core.db.base import Base
from core.settings.settings import get_settings
from model import AuthSession, Message, User, AuthFlow, AuthRateLimit, MfaFactor, PasswordReset  # Register the mapped tables.

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations(connection=None):
    if connection is None:
        context.configure(
            dialect_name=get_settings().url.get_backend_name(),
            target_metadata=target_metadata,
            literal_binds=True,
        )
    else:
        context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_online():
    engine = create_async_engine(get_settings().url, poolclass=pool.NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations()
else:
    asyncio.run(run_online())
