from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from elfy.config import Config
from elfy.core.context import Core, DeliveryError, UserInfo
from elfy.core.dialog import DialogService, Incoming
from elfy.core.events import EventService
from elfy.core.moderation import ModerationService
from elfy.core.replies import Reply, parse_component_id
from elfy.db.database import Database
from elfy.db.models import Base
from elfy.texts import Texts

ROOT = Path(__file__).resolve().parents[1]


def make_event(**overrides: int | str) -> dict:
    """Arguments for Repository.create_event: an event currently in its registration phase."""
    now = int(time.time())
    event = {"name": "Weihnachten Test", "registration": now - 3600, "assignment": now + 86400, "end": now + 2 * 86400}
    event.update(overrides)
    return event


def make_config() -> Config:
    return Config.from_dict(
        {
            "timezone": "Europe/Berlin",
            "maxMessageLength": 2000,
            "maxUserExclusions": 3,
            "moderationChannelId": "100",
            "moderationRoleId": "200",
            "allowedCountries": ["Deutschland", "Österreich", "Schweiz"],
        },
        token="",
        database_url="sqlite+aiosqlite:///:memory:",
    )


@dataclass
class FakeGateway:
    direct: list[tuple[int, Reply]] = field(default_factory=list)
    moderation: list[Reply] = field(default_factory=list)
    unreachable: set[int] = field(default_factory=set)
    moderation_unreachable: bool = False

    async def send_direct(self, user_id: int, reply: Reply) -> None:
        if user_id in self.unreachable:
            raise DeliveryError("unreachable")
        self.direct.append((user_id, reply))

    async def send_moderation(self, reply: Reply) -> None:
        if self.moderation_unreachable:
            raise DeliveryError("missing permissions")
        self.moderation.append(reply)

    def take(self, user_id: int) -> list[Reply]:
        """Return and forget all direct messages for a user."""
        mine = [reply for uid, reply in self.direct if uid == user_id]
        self.direct = [(uid, reply) for uid, reply in self.direct if uid != user_id]
        return mine


@dataclass
class App:
    core: Core
    dialog: DialogService
    moderation: ModerationService
    events: EventService
    gateway: FakeGateway
    database: Database


@dataclass
class Participant:
    """Simulates a Discord user talking to the bot."""

    app: App
    info: UserInfo
    last: list[Reply] = field(default_factory=list)

    @property
    def id(self) -> int:
        return self.info.id

    async def wichteln(self) -> str:
        answer = await self.app.dialog.contact_from_server(self.info)
        self.last = self.app.gateway.take(self.id)
        return answer

    async def say(self, text: str) -> list[Reply]:
        await self.app.dialog.handle(Incoming(user=self.info, text=text))
        self.last = self.app.gateway.take(self.id)
        return self.last

    async def click(self, label_or_value: str, *, custom_id: str | None = None) -> list[Reply]:
        """Click a button (by label) or choose a select option (by label or value) of the last replies."""
        if custom_id is None:
            custom_id, value = self._find(label_or_value)
        else:
            value = label_or_value
        component = parse_component_id(custom_id)
        assert component is not None
        if component.kind == "menu":
            incoming = Incoming(user=self.info, menu_action=component.action)
        else:
            incoming = Incoming(
                user=self.info, text=value if value is not None else component.value, answer_state=component.state
            )
        await self.app.dialog.handle(incoming)
        self.last = self.app.gateway.take(self.id)
        return self.last

    def _find(self, label: str) -> tuple[str, str | None]:
        for reply in self.last:
            for button in reply.buttons:
                if button.label == label or button.label.startswith(label + " ("):
                    return button.custom_id, None
            if reply.select is not None:
                for option_label, option_value in reply.select.options:
                    if label in (option_label, option_value):
                        return reply.select.custom_id, option_value
        available = [b.label for r in self.last for b in r.buttons]
        available += [o[0] for r in self.last if r.select for o in r.select.options]
        raise AssertionError(f"No component '{label}' in the last replies. Available: {available}")

    @property
    def text(self) -> str:
        return "\n".join(reply.text for reply in self.last)


@pytest.fixture
def texts() -> Texts:
    return Texts.load(ROOT / "config/texts.json")


@pytest.fixture
def config() -> Config:
    return make_config()


_DEFAULT_EVENT = object()


async def build_app(config: Config, texts: Texts, database: Database | None = None, event: object = _DEFAULT_EVENT) -> App:
    """``event``: arguments for an event created before the start (default: make_event()), None for no event."""
    if database is None:
        database = Database.from_url(config.database_url)
        async with database.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
    if event is _DEFAULT_EVENT:
        event = make_event()
    if event is not None:
        async with database.transaction() as repo:
            await repo.create_event(**event)
    gateway = FakeGateway()
    core = Core(config, texts, database, gateway)
    await core.start()
    dialog = DialogService(core, rng=random.Random(1))
    moderation = ModerationService(core, dialog, rng=random.Random(2))
    return App(core, dialog, moderation, EventService(core), gateway, database)


@pytest.fixture
async def app(config: Config, texts: Texts):
    application = await build_app(config, texts)
    yield application
    await application.database.close()


@pytest.fixture
def make_user(app: App):
    counter = iter(range(1000, 100000))

    def factory(name: str | None = None) -> Participant:
        user_id = next(counter)
        username = name or f"user{user_id}"
        return Participant(app, UserInfo(id=user_id, username=username, display_name=username.title()))

    return factory
