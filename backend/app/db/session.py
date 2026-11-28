"""Database engine and sessions (async SQLAlchemy)."""

from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.db.base import Base

SessionMaker = async_sessionmaker[AsyncSession]


def to_async_url(url: str) -> str:
    """Accept the URLs people actually paste and pick the async driver.

    Neon gives `postgresql://...` (some tools write `postgres://`); SQLite is `sqlite:///file`.
    """
    if url.startswith("postgres://"):
        url = "postgresql://" + url.removeprefix("postgres://")
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    if url.startswith("sqlite://") and not url.startswith("sqlite+"):
        url = "sqlite+aiosqlite://" + url.removeprefix("sqlite://")
    return url


def make_engine(url: str) -> AsyncEngine:
    url = to_async_url(url)
    kwargs: dict[str, Any] = {}
    is_sqlite = url.startswith("sqlite")
    if is_sqlite:
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url or url.rstrip("/").endswith("aiosqlite:"):
            # An in-memory DB lives inside ONE connection, so every session must share it.
            kwargs["poolclass"] = StaticPool
    else:
        # Neon scales to zero and closes idle connections; check them before use.
        kwargs["pool_pre_ping"] = True
        kwargs["pool_recycle"] = 300
    engine = create_async_engine(url, **kwargs)

    if is_sqlite:

        @event.listens_for(engine.sync_engine, "connect")
        def _enable_foreign_keys(dbapi_connection: Any, _record: Any) -> None:
            # SQLite ignores ON DELETE CASCADE unless this is switched on per connection.
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def make_sessionmaker(engine: AsyncEngine) -> SessionMaker:
    # expire_on_commit=False: objects stay readable after commit (needed in async code).
    return async_sessionmaker(engine, expire_on_commit=False)


async def create_tables(engine: AsyncEngine) -> None:
    """Create missing tables (dev/tests). Production uses Alembic migrations instead."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
