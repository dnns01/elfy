from __future__ import annotations

import re
from types import SimpleNamespace

import discord
import pytest

from elfy.bot.client import Elfy, user_info


@pytest.fixture
async def bot(config, texts):
    client = Elfy(config, texts)
    yield client
    await client.database.close()


async def test_no_privileged_intents(bot):
    intents = bot.intents
    assert not intents.message_content
    assert not intents.members
    assert not intents.presences
    assert intents.guilds and intents.dm_messages
    assert not intents.guild_messages


async def test_slash_commands(bot):
    commands = {command.name: command for command in bot.tree.get_commands()}
    assert set(commands) == {"wichteln", "orga"}
    subcommands = {c.name for c in commands["orga"].commands}
    assert subcommands == {
        "event-anlegen",
        "event-bearbeiten",
        "event-abschliessen",
        "status",
        "anmeldung-beenden",
        "auslosen",
        "auslosung-testen",
        "zuordnungen",
        "steckbriefe-verteilen",
        "steamcodes-verteilen",
    }
    for command in [commands["wichteln"], *commands["orga"].commands]:
        assert re.fullmatch(r"[-_\w]{1,32}", command.name)
        assert 1 <= len(command.description) <= 100
        command.to_dict(bot.tree)  # Must be serialisable for the sync.


def test_user_info_uses_global_name():
    user = SimpleNamespace(id=1, name="anna", global_name="Anna B.", nick="Server-Nick")
    assert user_info(user).display_name == "Anna B."
    assert user_info(SimpleNamespace(id=1, name="anna", global_name=None)).display_name == "anna"


def test_chosen_label():
    button = SimpleNamespace(custom_id="elfy:a:registration:yes", label="ja", options=None)
    select = SimpleNamespace(
        custom_id="elfy:a:informationCountry:", label=None, options=[discord.SelectOption(label="Österreich", value="Österreich")]
    )
    message = SimpleNamespace(components=[SimpleNamespace(children=[select]), SimpleNamespace(children=[button])])
    assert Elfy._chosen_label(message, "elfy:a:registration:yes", "yes") == "ja"
    assert Elfy._chosen_label(message, "elfy:a:informationCountry:", "Österreich") == "Österreich"
    assert Elfy._chosen_label(None, "x", "fallback") == "fallback"


@pytest.mark.parametrize("editing", [False, True])
async def test_event_form_fits_discord_limits(bot, editing):
    from elfy.bot.event_form import EventFormModal
    from elfy.core.events import EventForm

    modal = EventFormModal(bot, EventForm("Weihnachten 2027", "01.11.2027 18:00", ""), editing=editing)

    assert len(modal.title) <= 45
    labels = modal.to_dict()["components"]
    assert len(labels) <= 5
    assert all(len(label["label"]) <= 45 and len(label.get("description") or "") <= 100 for label in labels)
    assert [label["component"].get("value") for label in labels] == ["Weihnachten 2027", "01.11.2027 18:00", None]
    assert "Europe/Berlin" in labels[1]["description"]
