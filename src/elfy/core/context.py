from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Protocol

from elfy.config import Config
from elfy.core.replies import Reply
from elfy.db.database import Database
from elfy.db.models import Contact, Event
from elfy.db.repository import Repository
from elfy.domain.event import WichtelEvent
from elfy.texts import Texts

log = logging.getLogger(__name__)


class NoEventError(Exception):
    """There is no event yet (the moderation has to create one with /orga event-anlegen)."""


class DeliveryError(Exception):
    """A message could not be delivered (e.g. the user does not accept direct messages)."""


class Gateway(Protocol):
    """What the core needs from a chat platform."""

    async def send_direct(self, user_id: int, reply: Reply) -> None:
        """Send a direct message. Raises DeliveryError if that is not possible."""

    async def send_moderation(self, reply: Reply) -> None:
        """Send a message to the moderation channel."""


@dataclass(frozen=True)
class UserInfo:
    id: int
    username: str
    display_name: str


@dataclass
class OutgoingMessage:
    reply: Reply
    user_id: int | None = None
    """None means the moderation channel."""
    on_failure: Reply | None = None
    """Sent to ``failure_recipient`` if the delivery fails."""
    failure_recipient: int | None = None


@dataclass
class Outbox:
    """Messages are collected during a transaction and sent after it has been committed."""

    messages: list[OutgoingMessage] = field(default_factory=list)

    async def flush(self, gateway: Gateway) -> None:
        messages, self.messages = self.messages, []
        for message in messages:
            try:
                if message.user_id is None:
                    await gateway.send_moderation(message.reply)
                else:
                    await gateway.send_direct(message.user_id, message.reply)
            except DeliveryError:
                log.warning("Could not deliver a message to %s.", message.user_id)
                if message.on_failure is not None and message.failure_recipient is not None:
                    try:
                        await gateway.send_direct(message.failure_recipient, message.on_failure)
                    except DeliveryError:
                        log.warning("Could not deliver the failure notice to %s.", message.failure_recipient)


class Core:
    """Everything the services share."""

    def __init__(self, config: Config, texts: Texts, database: Database, gateway: Gateway):
        self.config = config
        self.texts = texts
        self.database = database
        self.gateway = gateway
        self._event: WichtelEvent | None = None
        """The current event (the most recently created one), cached because every input needs it."""
        # Serialises all state changing database work, so a moderation action (e.g. closing the registration)
        # cannot interleave with a participant's answer. The work inside is short; sending happens outside.
        self.write_lock = asyncio.Lock()

    async def start(self) -> None:
        async with self.database.transaction() as repo:
            event = await repo.get_latest_event()
        self.set_event(event)
        if event is None:
            log.warning("There is no event yet. Create one with /orga event-anlegen in the moderation channel.")

    def set_event(self, event: Event | None) -> None:
        """Update the cached current event (after it has been created or changed)."""
        self._event = None if event is None else Repository.to_wichtel_event(event)

    @property
    def has_event(self) -> bool:
        return self._event is not None

    @property
    def event(self) -> WichtelEvent:
        if self._event is None:
            raise NoEventError()
        return self._event

    @property
    def current_event_id(self) -> int:
        return self.event.id

    @staticmethod
    def contact_values(contact: Contact | UserInfo) -> dict[str, str]:
        """Values for the {contact.*} tokens. ``mention`` is clickable in Discord (and pings only if allowed)."""
        return {
            "name": contact.display_name,
            "nickname": contact.display_name,
            "tag": contact.username,
            "mention": f"<@{contact.id}>",
        }
