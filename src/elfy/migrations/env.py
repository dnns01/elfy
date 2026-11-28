"""Alembic environment. Migrations run synchronously (pysqlite) before the bot starts.

The bot passes the database URL itself (see ``elfy.db.database.run_migrations``). For manual alembic
commands (configured in pyproject.toml) it is taken from ELFY_DATABASE_URL, like when starting the bot.
"""

import logging
import os

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from elfy.config import DEFAULT_DATABASE_URL
from elfy.db.models import Base

config = context.config

if config.attributes.get("configure_logger", True):
    # Manual alembic command: show what autogenerate detects.
    logging.basicConfig(level=logging.WARNING, format="%(levelname)-5.5s [%(name)s] %(message)s")
    logging.getLogger("alembic").setLevel(logging.INFO)


def _database_url() -> str:
    if "database_url" in config.attributes:  # Set by the bot.
        return config.attributes["database_url"]
    from dotenv import load_dotenv

    load_dotenv()
    return os.environ.get("ELFY_DATABASE_URL", DEFAULT_DATABASE_URL)


target_metadata = Base.metadata


def _sync_url() -> str:
    url = make_url(_database_url())
    if url.drivername == "sqlite+aiosqlite":
        url = url.set(drivername="sqlite")
    return url.render_as_string(hide_password=False)


def run_migrations_offline() -> None:
    context.configure(url=_sync_url(), target_metadata=target_metadata, literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_sync_url())
    with engine.connect() as connection:
        # render_as_batch: SQLite cannot ALTER most things, batch mode recreates tables instead.
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
