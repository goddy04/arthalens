"""Database connection setup (SQLAlchemy 2.0, async).

- `engine`: a pool of reusable connections to PostgreSQL.
- `get_db_session`: gives each API request its own session and closes it afterwards.
"""

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Parent class for all database tables (models) we define later."""


def build_engine(*, test: bool = False) -> AsyncEngine:
    settings = get_settings()
    return create_async_engine(
        settings.database_url(test=test),
        pool_pre_ping=True,  # detect dropped connections before using them
        pool_size=5,
        max_overflow=5,
    )


engine: AsyncEngine = build_engine()
SessionFactory = async_sessionmaker(engine, expire_on_commit=False)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one database session per request."""
    async with SessionFactory() as session:
        yield session
