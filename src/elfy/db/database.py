from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from elfy.db.repository import Repository

MIGRATIONS_PATH = Path(__file__).resolve().parent.parent / "migrations"


def _configure_sqlite(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.execute("PRAGMA synchronous = FULL")
    cursor.close()


def create_engine(url: str) -> AsyncEngine:
    parsed = make_url(url)
    kwargs: dict = {}

    if parsed.get_backend_name() == "sqlite":
        database = parsed.database or ""
        if database in ("", ":memory:"):
            # One shared connection, otherwise every connection gets its own empty in-memory database:
            kwargs["poolclass"] = StaticPool
            kwargs["connect_args"] = {"check_same_thread": False}
        else:
            Path(database).parent.mkdir(parents=True, exist_ok=True)

    engine = create_async_engine(url, **kwargs)

    if parsed.get_backend_name() == "sqlite":
        event.listen(engine.sync_engine, "connect", _configure_sqlite)

    return engine


def run_migrations(url: str) -> None:
    """Upgrade the database to the newest schema version (synchronous, call before the event loop runs)."""
    from alembic import command
    from alembic.config import Config as AlembicConfig

    parsed = make_url(url)
    if parsed.get_backend_name() == "sqlite" and parsed.database not in (None, "", ":memory:"):
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)

    alembic_config = AlembicConfig()
    alembic_config.set_main_option("script_location", str(MIGRATIONS_PATH))
    alembic_config.attributes["database_url"] = url
    alembic_config.attributes["configure_logger"] = False
    command.upgrade(alembic_config, "head")


class Database:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine
        self._sessions = async_sessionmaker(engine, expire_on_commit=False)

    @classmethod
    def from_url(cls, url: str) -> Database:
        return cls(create_engine(url))

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[Repository]:
        """A unit of work: commits on success, rolls back on error."""
        session: AsyncSession
        async with self._sessions() as session:
            async with session.begin():
                yield Repository(session)

    async def close(self) -> None:
        await self.engine.dispose()
