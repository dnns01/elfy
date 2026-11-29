"""The discord.py client.

Intents: only ``guilds`` and ``dm_messages`` – no privileged intents.

* Direct messages contain their content even without the privileged Message Content intent, so the
  conversational dialog keeps working.
* Everything on servers uses slash commands (/wichteln and /orga …), which do not need the intent either.
* Member information (e.g. roles for the moderation check) comes with the interaction payload, so the
  privileged Server Members intent is not needed.
"""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import tasks

from elfy.bot.rendering import disabled_choice_view, render_reply
from elfy.config import Config
from elfy.core.context import Core, DeliveryError, UserInfo
from elfy.core.deadline import DeadlineService
from elfy.core.dialog import DialogService, Incoming
from elfy.core.events import EventService
from elfy.core.moderation import ModerationService
from elfy.core.replies import Reply, parse_component_id
from elfy.db.database import Database
from elfy.texts import Texts

log = logging.getLogger(__name__)


def user_info(user: discord.User | discord.Member) -> UserInfo:
    # The global display name (not the server nickname), like the original bot.
    return UserInfo(id=user.id, username=user.name, display_name=user.global_name or user.name)


class Elfy(discord.Client):
    def __init__(self, config: Config, texts: Texts, database: Database | None = None):
        intents = discord.Intents.none()
        intents.guilds = True
        intents.dm_messages = True

        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())

        self.config = config
        self.texts = texts
        self.database = database or Database.from_url(config.database_url)
        self.core = Core(config, texts, self.database, gateway=self)
        self.dialog = DialogService(self.core)
        self.moderation = ModerationService(self.core, self.dialog)
        self.events = EventService(self.core)
        self.deadline = DeadlineService(self.core, self.dialog, self.moderation)
        self.tree = app_commands.CommandTree(self)
        self._synced_guilds: set[int] = set()

        from elfy.bot.commands import register_commands

        register_commands(self)

    # ------------------------------------------------------------------ lifecycle

    async def setup_hook(self) -> None:
        await self.core.start()
        self._check_deadline.start()

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s).", self.user, self.user.id if self.user else "?")
        for guild in self.guilds:
            await self._sync_commands(guild)

    async def on_guild_join(self, guild: discord.Guild) -> None:
        await self._sync_commands(guild)

    async def _sync_commands(self, guild: discord.Guild) -> None:
        # Guild commands instead of global ones: they are available immediately (like in the original bot).
        if guild.id in self._synced_guilds:
            return
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        self._synced_guilds.add(guild.id)
        log.info("Synchronised slash commands for guild %s (%s).", guild.name, guild.id)

    async def close(self) -> None:
        self._check_deadline.cancel()
        await super().close()
        await self.database.close()

    @tasks.loop(minutes=1)
    async def _check_deadline(self) -> None:
        """Reminder before and closing at the registration deadline (also catches up after downtime)."""
        try:
            await self.deadline.check()
        except Exception:  # The loop must keep running.
            log.exception("Error while checking the registration deadline.")

    @_check_deadline.before_loop
    async def _before_check_deadline(self) -> None:
        await self.wait_until_ready()

    # ------------------------------------------------------------------ Gateway (used by the core)

    async def send_direct(self, user_id: int, reply: Reply) -> None:
        try:
            user = self.get_user(user_id) or await self.fetch_user(user_id)
            await self.send_rendered(user, reply)
        except (discord.Forbidden, discord.NotFound) as error:
            raise DeliveryError(str(error)) from error

    async def send_moderation(self, reply: Reply) -> None:
        channel = self.get_channel(self.config.moderation_channel_id) or await self.fetch_channel(
            self.config.moderation_channel_id
        )
        if not isinstance(channel, discord.abc.Messageable):
            raise DeliveryError("The moderation channel is not a text channel.")
        try:
            await self.send_rendered(channel, reply)
        except discord.HTTPException as error:  # E.g. missing permissions in the moderation channel.
            raise DeliveryError(str(error)) from error

    @staticmethod
    async def send_rendered(target: discord.abc.Messageable, reply: Reply) -> None:
        for kwargs in render_reply(reply):
            await target.send(**kwargs)

    # ------------------------------------------------------------------ events

    async def on_message(self, message: discord.Message) -> None:
        # Server messages are not readable without the Message Content intent and are not needed anyway.
        if message.guild is not None or message.author.bot:
            return
        if message.type not in (discord.MessageType.default, discord.MessageType.reply):
            return

        content = message.content
        if content.strip():
            await self.dialog.handle(Incoming(user=user_info(message.author), text=content))
        elif message.attachments:
            # Only an attachment (with text, the attachment is simply ignored).
            await self.dialog.handle(Incoming(user=user_info(message.author), attachment_only=True))

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        """Handles all buttons and select menus of the bot (application commands are handled by the tree)."""
        if interaction.type is not discord.InteractionType.component or interaction.data is None:
            return

        custom_id = str(interaction.data.get("custom_id", ""))
        component = parse_component_id(custom_id)
        if component is None:
            return

        user = user_info(interaction.user)

        if component.kind == "answer":
            selected = interaction.data.get("values")
            value = str(selected[0]) if selected else component.value
            label = self._chosen_label(interaction.message, custom_id, value)
            # Acknowledge by replacing the components with the chosen answer (like the original bot):
            await interaction.response.edit_message(view=disabled_choice_view(label))
            incoming = Incoming(user=user, text=value, answer_state=component.state)
        else:
            await interaction.response.defer()
            incoming = Incoming(user=user, menu_action=component.action)

        try:
            await self.dialog.handle(incoming)
        except Exception:
            log.exception("Error while handling the interaction %s of user %s.", custom_id, user.id)

    @staticmethod
    def _chosen_label(message: discord.Message | None, custom_id: str, value: str) -> str:
        if message is not None:
            for row in message.components:
                for child in getattr(row, "children", []):
                    if getattr(child, "custom_id", None) != custom_id:
                        continue
                    options = getattr(child, "options", None)
                    if options:
                        for option in options:
                            if option.value == value:
                                return option.label
                    label = getattr(child, "label", None)
                    if label:
                        return label
        return value
