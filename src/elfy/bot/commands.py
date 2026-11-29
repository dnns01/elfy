"""Slash commands.

* ``/wichteln``  – public: start the registration (the bot then continues in direct messages).
* ``/orga …``    – moderation: only for members with the moderation role, only in the moderation channel.
  ``/orga event-anlegen`` and ``/orga event-bearbeiten`` open a form (modal) for the event's name and times,
  ``/orga event-abschliessen`` asks for confirmation with a button.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from elfy.bot.event_form import EndEventView, EventFormModal
from elfy.bot.rendering import render_reply
from elfy.core.context import NoEventError
from elfy.core.replies import Reply
from elfy.domain.event import EventPhase

if TYPE_CHECKING:
    from elfy.bot.client import Elfy

log = logging.getLogger(__name__)


class ModerationOnly(app_commands.CheckFailure):
    pass


async def _send_replies(interaction: discord.Interaction, replies: list[Reply], ephemeral: bool = False) -> None:
    sent = False
    for reply in replies:
        for kwargs in render_reply(reply):
            kwargs.pop("view", None)  # Moderation replies have no components.
            await interaction.followup.send(**kwargs, ephemeral=ephemeral)
            sent = True
    if not sent:
        await interaction.followup.send("​", ephemeral=ephemeral)


def register_commands(bot: Elfy) -> None:
    tree = bot.tree
    texts = bot.texts

    @tree.command(name="wichteln", description="Melde dich zum Wichteln an – ich schreibe dir dann eine Direktnachricht.")
    @app_commands.guild_only()
    async def wichteln(interaction: discord.Interaction) -> None:
        from elfy.bot.client import user_info

        await interaction.response.defer(ephemeral=True, thinking=True)
        answer = await bot.dialog.contact_from_server(user_info(interaction.user), interaction.channel_id)
        await interaction.followup.send(answer, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    def is_moderator(interaction: discord.Interaction) -> bool:
        if interaction.channel_id != bot.config.moderation_channel_id:
            raise ModerationOnly()
        roles = getattr(interaction.user, "roles", [])
        if not any(role.id == bot.config.moderation_role_id for role in roles):
            raise ModerationOnly()
        return True

    orga = app_commands.Group(name="orga", description="Befehle für die Wichtelorga", guild_only=True)

    def moderation_command(name: str, description: str, *, ephemeral: bool = False):
        def decorator(function: Callable[[], Awaitable[Reply | list[Reply]]]):
            @orga.command(name=name, description=description)
            @app_commands.check(is_moderator)
            async def command(interaction: discord.Interaction) -> None:
                await interaction.response.defer(thinking=True, ephemeral=ephemeral)
                result = await function()
                await _send_replies(interaction, result if isinstance(result, list) else [result], ephemeral)

            return command

        return decorator

    @orga.command(name="event-anlegen", description="Legt ein neues Wichtel-Event an (öffnet ein Formular).")
    @app_commands.check(is_moderator)
    async def create_event(interaction: discord.Interaction) -> None:
        form = await bot.events.new_event_form()
        if isinstance(form, Reply):
            await interaction.response.send_message(form.text, ephemeral=True)
        else:
            await interaction.response.send_modal(EventFormModal(bot, form, editing=False))

    @orga.command(name="event-bearbeiten", description="Ändert Name und Zeiten des aktuellen Wichtel-Events.")
    @app_commands.check(is_moderator)
    async def edit_event(interaction: discord.Interaction) -> None:
        form = bot.events.edit_event_form()
        if isinstance(form, Reply):
            await interaction.response.send_message(form.text, ephemeral=True)
        else:
            await interaction.response.send_modal(EventFormModal(bot, form, editing=True))

    @orga.command(name="event-abschliessen", description="Schließt das aktuelle Wichtel-Event ab (danach ist ein neues möglich).")
    @app_commands.check(is_moderator)
    async def end_event(interaction: discord.Interaction) -> None:
        question = bot.events.completion_question()
        view = EndEventView(bot) if bot.events.core.event.phase is not EventPhase.ENDED else discord.utils.MISSING
        await interaction.response.send_message(question.text, ephemeral=True, view=view)

    @moderation_command("status", "Zeigt den aktuellen Status des Wichtelns.")
    async def status() -> Reply:
        return await bot.moderation.status()

    @moderation_command("anmeldung-beenden", "Beendet die Anmeldung sofort (sonst automatisch zum Anmeldeschluss).")
    async def end_registration() -> list[Reply]:
        return await bot.moderation.end_registration()

    @moderation_command("auslosen", "Führt die Auslosung durch.")
    async def run_assignment() -> Reply:
        return await bot.moderation.run_assignment()

    @moderation_command(
        "auslosung-testen", "Probelauf der Auslosung mit den aktuellen Anmeldungen (speichert nichts).", ephemeral=True
    )
    async def simulate_assignment() -> Reply:
        return await bot.moderation.simulate_assignment()

    @moderation_command("zuordnungen", "Zeigt die ausgelosten Paare an (nur für dich sichtbar).", ephemeral=True)
    async def list_assignments() -> Reply:
        return await bot.moderation.list_assignments()

    @moderation_command("steckbriefe-verteilen", "Schickt allen Wichtelpaten den Steckbrief ihres Wichtelkindes.")
    async def distribute_profiles() -> list[Reply]:
        return await bot.moderation.distribute_profiles()

    @moderation_command("steamcodes-verteilen", "Schickt allen Wichteln die Liste der Steamfreundschaftscodes.")
    async def distribute_steam_codes() -> list[Reply]:
        return await bot.moderation.distribute_steam_friendship_codes()

    tree.add_command(orga)

    @tree.error
    async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        if isinstance(error, ModerationOnly):
            message = texts.moderationNotAllowed
        elif isinstance(getattr(error, "original", None), NoEventError):
            message = texts.moderationNoEvent
        else:
            log.exception("Error in application command.", exc_info=error)
            message = "Da ist leider etwas schiefgegangen. Details stehen im Log."

        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
