"""Rendering of core ``Reply`` objects as discord.py message arguments."""

from __future__ import annotations

from typing import Any

import discord

from elfy.core.replies import ButtonStyle, Reply
from elfy.textutils import split_text

MAX_CONTENT_LENGTH = 2000 - 16  # Safety margin, like the original bot.
MAX_EMBEDS_PER_MESSAGE = 10
MAX_EMBED_TOTAL = 6000
MAX_EMBED_FIELDS = 25
MAX_FIELD_NAME = 256
MAX_FIELD_VALUE = 1024
MAX_TITLE = 256
MAX_DESCRIPTION = 4096
MAX_BUTTONS_PER_ROW = 5

_STYLES = {
    ButtonStyle.PRIMARY: discord.ButtonStyle.primary,
    ButtonStyle.SECONDARY: discord.ButtonStyle.secondary,
    ButtonStyle.SUCCESS: discord.ButtonStyle.success,
    ButtonStyle.DANGER: discord.ButtonStyle.danger,
}


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _embed_length(embed: discord.Embed) -> int:
    return len(embed)


def build_view(reply: Reply) -> discord.ui.View | None:
    """Build a view for the components.

    The view is stopped before it is returned: discord.py then does not keep it in memory. All interactions are
    handled centrally via their custom IDs (see Elfy.on_interaction), which also survives restarts.
    """
    if not reply.buttons and reply.select is None:
        return None

    view = discord.ui.View(timeout=None)
    row = 0

    if reply.select is not None:
        select = discord.ui.Select(
            custom_id=reply.select.custom_id,
            placeholder=_truncate(reply.select.placeholder, 150),
            options=[
                discord.SelectOption(label=_truncate(label, 100), value=value) for label, value in reply.select.options[:25]
            ],
            row=row,
        )
        view.add_item(select)
        row += 1

    for index, button in enumerate(reply.buttons):
        view.add_item(
            discord.ui.Button(
                label=_truncate(button.label, 80),
                custom_id=button.custom_id,
                style=_STYLES[button.style],
                row=min(row + index // MAX_BUTTONS_PER_ROW, 4),
            )
        )

    view.stop()
    return view


def disabled_choice_view(label: str) -> discord.ui.View:
    """Replaces the components of an answered prompt with a single disabled button showing the answer."""
    view = discord.ui.View(timeout=None)
    view.add_item(
        discord.ui.Button(label=_truncate(label, 80), style=discord.ButtonStyle.primary, disabled=True, custom_id="elfy:done")
    )
    view.stop()
    return view


def _compact_embeds(reply: Reply) -> list[discord.Embed]:
    embeds: list[discord.Embed] = []
    current = discord.Embed()

    for field in (f for f in reply.fields if f.compact):
        name = _truncate(field.headline, MAX_FIELD_NAME)
        value = _truncate(field.text or "–", MAX_FIELD_VALUE)
        if len(current.fields) >= MAX_EMBED_FIELDS or _embed_length(current) + len(name) + len(value) > MAX_EMBED_TOTAL:
            embeds.append(current)
            current = discord.Embed()
        current.add_field(name=name, value=value, inline=False)

    if current.fields:
        embeds.append(current)
    return embeds


def _normal_embeds(reply: Reply) -> list[discord.Embed]:
    return [
        discord.Embed(title=_truncate(f.headline, MAX_TITLE), description=_truncate(f.text or "–", MAX_DESCRIPTION))
        for f in reply.fields
        if not f.compact
    ]


def _pack(embeds: list[discord.Embed]) -> list[list[discord.Embed]]:
    """Group embeds into messages, respecting Discord's per message limits."""
    groups: list[list[discord.Embed]] = []
    current: list[discord.Embed] = []
    total = 0
    for embed in embeds:
        length = _embed_length(embed)
        if current and (len(current) >= MAX_EMBEDS_PER_MESSAGE or total + length > MAX_EMBED_TOTAL):
            groups.append(current)
            current, total = [], 0
        current.append(embed)
        total += length
    if current:
        groups.append(current)
    return groups


def render_reply(reply: Reply) -> list[dict[str, Any]]:
    """Turn a reply into a list of keyword argument dicts for ``Messageable.send``."""
    messages: list[dict[str, Any]] = [{"content": chunk} for chunk in split_text(reply.text, MAX_CONTENT_LENGTH)]

    first_embeds = _compact_embeds(reply)

    for index, group in enumerate(_pack(first_embeds)):
        if index == 0 and messages:
            messages[-1]["embeds"] = group
        else:
            messages.append({"embeds": group})

    for group in _pack(_normal_embeds(reply)):
        messages.append({"embeds": group})

    view = build_view(reply)
    if view is not None:
        if not messages:
            messages.append({"content": "​"})
        messages[-1]["view"] = view

    # User mentions are shown as clickable names but never ping anybody; only the moderation role can be pinged.
    allowed_mentions = discord.AllowedMentions.none()
    if reply.mention_roles:
        allowed_mentions.roles = True
    for message in messages:
        message["allowed_mentions"] = allowed_mentions

    return messages
