"""event completion by the moderation, reminder before the registration deadline

The fixed end time of an event is replaced by ``ended_at``, which the moderation sets with
/orga event-abschliessen. Events whose end time has already passed count as completed.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

import elfy.db.models

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_event = sa.table(
    "event",
    sa.column("end_at", elfy.db.models.UTCDateTime()),
    sa.column("ended_at", elfy.db.models.UTCDateTime()),
    sa.column("assignment_at", elfy.db.models.UTCDateTime()),
)


def upgrade() -> None:
    with op.batch_alter_table("event", schema=None) as batch_op:
        batch_op.add_column(sa.Column("registration_reminder_sent_at", elfy.db.models.UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column("ended_at", elfy.db.models.UTCDateTime(), nullable=True))

    op.execute(_event.update().where(_event.c.end_at <= datetime.now(UTC)).values(ended_at=_event.c.end_at))

    with op.batch_alter_table("event", schema=None) as batch_op:
        batch_op.drop_column("end_at")


def downgrade() -> None:
    with op.batch_alter_table("event", schema=None) as batch_op:
        batch_op.add_column(sa.Column("end_at", elfy.db.models.UTCDateTime(), nullable=True))

    # Running events get an end shortly after the registration deadline (the old schema requires one):
    op.execute(_event.update().values(end_at=sa.func.coalesce(_event.c.ended_at, _event.c.assignment_at)))

    with op.batch_alter_table("event", schema=None) as batch_op:
        batch_op.alter_column("end_at", existing_type=elfy.db.models.UTCDateTime(), nullable=False)
        batch_op.drop_column("ended_at")
        batch_op.drop_column("registration_reminder_sent_at")
