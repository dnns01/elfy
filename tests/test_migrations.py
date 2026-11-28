from __future__ import annotations

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

from elfy.db.database import run_migrations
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
