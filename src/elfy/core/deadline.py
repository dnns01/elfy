"""The registration deadline: a reminder some time before it, and closing the registration when it is reached.

``check()`` is called regularly (every minute) by the bot. Everything it needs is in the database, so nothing
is lost when the bot is offline at the due time: the reminder or the closing is simply done at the next start.
"""

from __future__ import annotations

import logging
import time

from elfy.core.context import Core
from elfy.core.dialog import UNFINISHED_STATES, DialogService
from elfy.core.events import discord_time
from elfy.core.moderation import ModerationService
from elfy.core.replies import Reply
from elfy.db.models import Event, utc_now
from elfy.texts import render

log = logging.getLogger(__name__)


class DeadlineService:
    def __init__(self, core: Core, dialog: DialogService, moderation: ModerationService):
        self.core = core
        self.dialog = dialog
        self.moderation = moderation
        self.texts = core.texts

    async def check(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        if not self.core.has_event:
            return

        async with self.core.database.transaction() as repo:
            event = await repo.session.get(Event, self.core.current_event_id)
            assert event is not None
            if event.registration_closed_at is not None or event.ended_at is not None:
                return
            registration = event.registration_at.timestamp()
            deadline = event.assignment_at.timestamp()
            reminder_due = (
                self.core.config.registration_reminder_hours > 0
                and event.registration_reminder_sent_at is None
                and now >= deadline - self.core.config.registration_reminder_hours * 3600
            )

        if now >= deadline:
            await self.close_registration()
        elif reminder_due and now >= registration:
            await self.send_reminder()

    async def close_registration(self) -> None:
        log.info("The registration deadline has been reached, closing the registration.")
        replies = await self.moderation.end_registration()
        await self._to_moderation([Reply(self.texts.moderationRegistrationClosedAutomatically), *replies])

    async def send_reminder(self) -> None:
        messages: list[tuple[int, list[Reply]]] = []

        async with self.core.write_lock, self.core.database.transaction() as repo:
            event = await repo.session.get(Event, self.core.current_event_id)
            assert event is not None
            if event.registration_reminder_sent_at is not None or event.registration_closed_at is not None:
                return  # Somebody was faster (e.g. /orga anmeldung-beenden).
            event.registration_reminder_sent_at = utc_now()

            deadline = int(event.assignment_at.timestamp())
            deadline_values = {"deadline": discord_time(deadline, "F"), "deadlineRelative": discord_time(deadline, "R")}
            unfinished = await repo.get_participations(event.id, registered=False, states=UNFINISHED_STATES)
            registered_count = await repo.count_participations(event.id, registered=True)
            for participation in unfinished:
                replies = await self.dialog.continue_prompt(
                    repo, event, participation, self.texts.registrationReminder, **deadline_values
                )
                messages.append((participation.contact_id, replies))
            contacts = {p.contact_id: p.contact for p in unfinished}
            event_name = event.name

        log.info("Sending the reminder before the registration deadline to %d participants.", len(messages))
        failed: list[str] = []
        for user_id, replies in messages:
            try:
                for reply in replies:
                    await self.core.gateway.send_direct(user_id, reply)
            except Exception:  # DeliveryError or anything unexpected: the others still get their reminder.
                log.warning("Could not deliver the registration reminder to %s.", user_id, exc_info=True)
                contact = contacts[user_id]
                failed.append(f"{contact.display_name} ({contact.username})")

        summary = render(
            self.texts.moderationRegistrationReminder,
            currentEventName=event_name,
            waitingMemberCount=registered_count,
            unfinishedCount=len(messages),
            **deadline_values,
        )
        await self._to_moderation(self.moderation.distribution_replies(summary, failed))

    async def _to_moderation(self, replies: list[Reply]) -> None:
        for reply in replies:
            try:
                await self.core.gateway.send_moderation(reply)
            except Exception:
                log.exception("Could not send a message to the moderation channel.")
