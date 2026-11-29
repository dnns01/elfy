from __future__ import annotations

from datetime import UTC, datetime, timedelta

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config as AlembicConfig
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text

from elfy.db.database import MIGRATIONS_PATH, run_migrations
from elfy.db.models import Base


def test_migrations_match_models(tmp_path):
    path = tmp_path / "test.sqlite"
    run_migrations(f"sqlite+aiosqlite:///{path}")
    run_migrations(f"sqlite+aiosqlite:///{path}")  # Idempotent.

    engine = create_engine(f"sqlite:///{path}")
    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()

    assert differences == []


def test_fixed_end_times_become_completed_events(tmp_path):
    """0002: events whose end time has passed count as completed, running ones stay open."""
    path = tmp_path / "old.sqlite"
    alembic_config = AlembicConfig()
    alembic_config.set_main_option("script_location", str(MIGRATIONS_PATH))
    alembic_config.attributes["database_url"] = f"sqlite+aiosqlite:///{path}"
    alembic_config.attributes["configure_logger"] = False
    command.upgrade(alembic_config, "0001")

    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    past, future = now - timedelta(days=30), now + timedelta(days=30)
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        for name, end in (("Alt", past), ("Laufend", future)):
            connection.execute(
                text(
                    "INSERT INTO event (name, registration_at, assignment_at, end_at, created_at)"
                    " VALUES (:name, :start, :start, :end, :start)"
                ),
                {"name": name, "start": str(past - timedelta(days=60)), "end": str(end)},
            )

    run_migrations(f"sqlite+aiosqlite:///{path}")

    with engine.connect() as connection:
        rows = dict(connection.execute(text("SELECT name, ended_at FROM event")).all())
    engine.dispose()
    assert rows["Laufend"] is None
    assert datetime.fromisoformat(str(rows["Alt"])) == past
