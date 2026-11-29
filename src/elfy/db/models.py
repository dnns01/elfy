"""SQLAlchemy models.

Compared to the original TypeScript schema, participation is now tracked per event:

* ``contact``       – every Discord user that ever talked to the bot.
* ``information``   – the questionnaire answers of a contact. Kept across events so that the previous answers
                      can be offered again. ``NULL`` means "not answered yet", an empty string means "answered
                      with nothing".
* ``event``         – Wichtel events (synchronised from the config on start-up).
* ``participation`` – a contact taking part in an event, including the conversation state. Replaces the old
                      contact type/state combination: registered = ``registered_at IS NOT NULL``,
                      Wichtel = has a relationship in the event.
* ``relationship``  – the assignment (giver -> taker) per event.
* ``exclusion``     – pairs that must not be assigned (per event or, with ``event_id IS NULL``, permanently).
* ``message_log``   – log of all messages the bot processed.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from elfy.domain.enums import ExclusionReason, GiftType, State


def utc_now() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Stores datetimes as UTC and always returns timezone aware values (SQLite drops the timezone)."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetimes are not allowed.")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


def _enum(enum_class: type) -> Enum:
    return Enum(
        enum_class,
        native_enum=False,
        length=40,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class Base(DeclarativeBase):
    pass


class Contact(Base):
    __tablename__ = "contact"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    """The Discord user ID."""
    username: Mapped[str] = mapped_column(String(64), index=True)
    """The unique Discord user name (formerly the tag)."""
    display_name: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)

    information: Mapped[Information | None] = relationship(back_populates="contact", uselist=False, lazy="raise")


class Information(Base):
    __tablename__ = "information"

    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), primary_key=True)
    gift_type_as_giver: Mapped[GiftType | None] = mapped_column(_enum(GiftType))
    gift_type_as_taker: Mapped[GiftType | None] = mapped_column(_enum(GiftType))
    address: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(String(64))
    steam_friendship_code: Mapped[str | None] = mapped_column(String(64))
    digital_address: Mapped[str | None] = mapped_column(Text)
    international_allowed: Mapped[bool | None] = mapped_column(Boolean)
    wish_list: Mapped[str | None] = mapped_column(Text)
    allergies: Mapped[str | None] = mapped_column(Text)
    gift_exclusion: Mapped[str | None] = mapped_column(Text)
    user_exclusion: Mapped[str | None] = mapped_column(Text)
    free_text: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)

    contact: Mapped[Contact] = relationship(back_populates="information", lazy="raise")


class Event(Base):
    __tablename__ = "event"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    registration_at: Mapped[datetime] = mapped_column(UTCDateTime)
    assignment_at: Mapped[datetime] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    registration_reminder_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """When the reminder before the registration deadline was sent; reset if the deadline is postponed."""
    registration_closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """Set by the moderation (/orga event-abschliessen); afterwards a new event can be created."""
    """Set by the moderation when the registration is closed; afterwards nobody can (re-)register."""


class Participation(Base):
    __tablename__ = "participation"
    __table_args__ = (UniqueConstraint("event_id", "contact_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("event.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"), index=True)
    state: Mapped[State] = mapped_column(_enum(State))
    single_edit: Mapped[bool] = mapped_column(Boolean, default=False)
    """True while a single answer is being changed (instead of running through the whole questionnaire)."""
    registered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    """Set once the questionnaire has been completed; None while (still/again) unregistered."""
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)

    contact: Mapped[Contact] = relationship(lazy="raise")

    @property
    def is_registered(self) -> bool:
        return self.registered_at is not None


class Relationship(Base):
    __tablename__ = "relationship"
    __table_args__ = (
        UniqueConstraint("event_id", "giver_id"),
        UniqueConstraint("event_id", "taker_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("event.id", ondelete="CASCADE"), index=True)
    giver_id: Mapped[int] = mapped_column(ForeignKey("contact.id"))
    taker_id: Mapped[int] = mapped_column(ForeignKey("contact.id"))


class Exclusion(Base):
    __tablename__ = "exclusion"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("event.id", ondelete="CASCADE"), index=True)
    """None means the exclusion applies to all events."""
    giver_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"))
    taker_id: Mapped[int] = mapped_column(ForeignKey("contact.id", ondelete="CASCADE"))
    reason: Mapped[ExclusionReason] = mapped_column(_enum(ExclusionReason))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class MessageLog(Base):
    __tablename__ = "message_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contact_id: Mapped[int] = mapped_column(BigInteger, index=True)
    username: Mapped[str] = mapped_column(String(64))
    channel_id: Mapped[int | None] = mapped_column(BigInteger)
    """None for direct messages."""
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
