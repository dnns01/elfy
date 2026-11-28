from __future__ import annotations

import json
import re

import discord
import pytest
from conftest import ROOT

from elfy.bot.rendering import build_view, render_reply
from elfy.core.replies import ButtonSpec, ProfileField, Reply, SelectSpec, answer_id, menu_id, parse_component_id
from elfy.domain.enums import State
from elfy.texts import TOKEN_PATTERN, render
from elfy.textutils import split_text


def test_render_tokens():
    assert render("Hallo {contact.nickname}, {var.x}!", contact={"nickname": "Anna"}, x=3) == "Hallo Anna, 3!"
    assert render("{contact.name}: {command.name}", contact={"name": "A"}, name="B") == "A: B"
    with pytest.raises(KeyError):
        render("{var.missing}")


def test_all_texts_only_use_known_token_objects():
    texts = json.loads((ROOT / "config/texts.json").read_text(encoding="utf-8"))
    objects = {match.group(1) for text in texts.values() for match in TOKEN_PATTERN.finditer(text)}
    assert objects <= {"contact", "var", "date"}


def test_split_text():
    text = "Wort " * 1000
    blocks = split_text(text, 100)
    assert all(len(b) <= 100 for b in blocks)
    assert " ".join(blocks).split() == text.split()

    assert split_text("x" * 250, 100) == ["x" * 100, "x" * 100, "x" * 50]
    assert split_text("Zeile eins\nZeile zwei", 15) == ["Zeile eins", "Zeile zwei"]
    assert split_text("   ", 10) == []


def test_component_ids_roundtrip():
    parsed = parse_component_id(answer_id(State.REGISTRATION, "yes"))
    assert (parsed.kind, parsed.state, parsed.value) == ("answer", State.REGISTRATION, "yes")
    assert parse_component_id(menu_id("callMods")).action == "callMods"
    assert parse_component_id("elfy:a:unknownState:x") is None
    assert parse_component_id("other") is None


async def test_render_reply_with_profile_and_components():
    reply = Reply(
        "Text " * 600,
        buttons=[ButtonSpec(f"B{i}", f"elfy:m:b{i}") for i in range(7)],
        select=SelectSpec("Wähle", "elfy:a:informationCountry:", (("A", "a"), ("B", "b"))),
        fields=[ProfileField("Name", "Anna", True), ProfileField("Leer", "", True)]
        + [ProfileField(f"Lang {i}", "y" * 2000, False) for i in range(5)],
    )

    messages = render_reply(reply)

    assert all(len(m.get("content", "")) <= 2000 for m in messages)
    assert messages[1]["embeds"][0].fields[1].value == "–"
    normal = [m for m in messages if "embeds" in m and m["embeds"][0].title]
    assert sum(len(m["embeds"]) for m in normal) == 5
    assert all(sum(len(e) for e in m["embeds"]) <= 6000 for m in normal)
    view = messages[-1]["view"]
    assert view.is_finished()  # Not stored by discord.py; handled via custom IDs.
    assert len(view.children) == 8
    assert isinstance(view.children[0], discord.ui.Select)
    assert all(m["allowed_mentions"].roles is False for m in messages)


async def test_view_only_message_gets_content():
    messages = render_reply(Reply(buttons=[ButtonSpec("x", "elfy:m:x")]))
    assert messages == [{"content": "​", "view": messages[0]["view"], "allowed_mentions": messages[0]["allowed_mentions"]}]
    assert build_view(Reply("nur Text")) is None


def test_custom_ids_fit_discord_limit():
    for state in State:
        assert len(answer_id(state, "x" * 20)) <= 100
    for key in ("registration", "changeInformation", "showOwnTakerProfile", "writeOwnGiftGiver", "callMods"):
        assert len(menu_id(key)) <= 100


def test_texts_file_matches_the_code(texts):
    """Every text the code asks for exists, and every text in config/texts.json is used somewhere."""
    from elfy.core.questionnaire import QUESTIONS

    source = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "src/elfy").rglob("*.py"))
    keys = texts.keys()

    requested = set(re.findall(r"\btexts\.(\w+)", source)) - {"load", "keys", "bool_value", "json"}
    requested |= set(re.findall(r'\b_(?:text|render|confirmation|start_message)\([^")]*"(\w+)"', source))
    requested |= {q.text_key for q in QUESTIONS} | {q.label_key for q in QUESTIONS}
    requested |= {q.invalid_text_key for q in QUESTIONS if q.invalid_text_key}
    assert requested - keys == set(), "Texts missing in config/texts.json"

    unused = {key for key in keys if not re.search(rf"\b{key}\b", source)}
    assert unused == set(), "Texts in config/texts.json that the code never uses"


async def test_moderation_notice_pings_only_the_role():
    [message] = render_reply(Reply("<@&1> Der Wichtel <@2> bittet um Hilfe.", mention_roles=True))
    assert message["allowed_mentions"].to_dict() == {"parse": ["roles"]}
