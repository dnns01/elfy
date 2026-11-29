"""The form (modal) for creating and changing events."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from elfy.bot.rendering import render_reply
from elfy.core.events import EventForm
from elfy.core.replies import Reply
from elfy.texts import render

if TYPE_CHECKING:
    from elfy.bot.client import Elfy

log = logging.getLogger(__name__)

# Modals live only in the memory of the running bot; an open form becomes unusable after a restart.
_FORM_TIMEOUT = 15 * 60
_EXAMPLE_MOMENT = "01.12.2027 18:00"


class EventFormModal(discord.ui.Modal):
    def __init__(self, bot: Elfy, form: EventForm, *, editing: bool):
        texts = bot.texts
        super().__init__(title=texts.eventFormEditTitle if editing else texts.eventFormCreateTitle, timeout=_FORM_TIMEOUT)
        self.bot = bot
        self.editing = editing

        def labelled(text: str, description: str | None, text_input: discord.ui.TextInput) -> discord.ui.Label:
            return discord.ui.Label(text=text, description=description, component=text_input)

        hint = render(texts.eventFieldFormatHint, timezone=bot.config.timezone.key)

        def moment_input(default: str) -> discord.ui.TextInput:
            return discord.ui.TextInput(default=default or None, placeholder=_EXAMPLE_MOMENT, max_length=32)

        self.name_input = discord.ui.TextInput(default=form.name or None, max_length=128)
        self.registration_input = moment_input(form.registration)
        self.assignment_input = moment_input(form.assignment)
        self.add_item(labelled(texts.eventFieldName, None, self.name_input))
        self.add_item(labelled(texts.eventFieldRegistration, hint, self.registration_input))
        self.add_item(labelled(texts.eventFieldAssignment, texts.eventFieldAssignmentHint, self.assignment_input))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        form = EventForm(
            name=self.name_input.value,
            registration=self.registration_input.value,
            assignment=self.assignment_input.value,
        )
        events = self.bot.events
        result = await (events.update_event(form) if self.editing else events.create_event(form))

        if result.success:
            # Visible for the whole moderation channel.
            await _respond(interaction, result.reply, ephemeral=False)
        else:
            # Only for the submitter, with a button to correct the input without typing everything again.
            await _respond(interaction, result.reply, ephemeral=True, view=_ReopenView(self.bot, result.form, self.editing))

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        log.exception("Error in the event form.", exc_info=error)
        message = "Da ist leider etwas schiefgegangen. Details stehen im Log."
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


class _ReopenView(discord.ui.View):
    def __init__(self, bot: Elfy, form: EventForm, editing: bool):
        super().__init__(timeout=_FORM_TIMEOUT)
        self.bot = bot
        self.form = form
        self.editing = editing
        label = bot.texts.eventFormReopen
        button: discord.ui.Button = discord.ui.Button(label=label, style=discord.ButtonStyle.primary)
        button.callback = self._reopen
        self.add_item(button)

    async def _reopen(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(EventFormModal(self.bot, self.form, editing=self.editing))


async def _respond(
    interaction: discord.Interaction, reply: Reply, *, ephemeral: bool, view: discord.ui.View | None = None
) -> None:
    messages = render_reply(reply)
    for index, kwargs in enumerate(messages):
        kwargs.pop("view", None)
        if index == len(messages) - 1 and view is not None:
            kwargs["view"] = view
        if index == 0:
            await interaction.response.send_message(**kwargs, ephemeral=ephemeral)
        else:
            await interaction.followup.send(**kwargs, ephemeral=ephemeral)


class EndEventView(discord.ui.View):
    """The confirmation for /orga event-abschliessen (completing cannot be undone)."""

    def __init__(self, bot: Elfy):
        super().__init__(timeout=_FORM_TIMEOUT)
        self.bot = bot
        button: discord.ui.Button = discord.ui.Button(label=bot.texts.eventEndConfirm, style=discord.ButtonStyle.danger)
        button.callback = self._confirm
        self.add_item(button)

    async def _confirm(self, interaction: discord.Interaction) -> None:
        # Remove the button from the (ephemeral) question, then announce the result to the whole channel:
        await interaction.response.edit_message(view=None)
        reply = await self.bot.events.end_event()
        for kwargs in render_reply(reply):
            kwargs.pop("view", None)
            await interaction.followup.send(**kwargs)
