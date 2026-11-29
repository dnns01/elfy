"""Creating, changing and completing events (``/orga event-anlegen``, ``event-bearbeiten``, ``event-abschliessen``).

The current event is always the most recently created one. A new event can only be created when the moderation
has completed the current one (or nobody has joined it yet), so participants can never be "lost" in an event
nobody looks at. There is no fixed end time: the end (unpacking together) is agreed on later.

Once the registration is closed, the times are history and cannot be changed any more (only the name).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import datetime

from elfy.core.context import Core
from elfy.core.replies import Reply
from elfy.db.models import Event, utc_now
from elfy.domain.event import EventPhase, WichtelEvent, format_moment, next_event_name, parse_moment, shift_years
from elfy.texts import render


@dataclass(frozen=True)
class EventForm:
    """The (raw, unparsed) input of the event form."""

    name: str = ""
    registration: str = ""
    assignment: str = ""


@dataclass(frozen=True)
class EventFormResult:
    reply: Reply
    success: bool
    form: EventForm
    """The submitted input, so the form can be opened again with it after an error."""


class EventService:
    def __init__(self, core: Core):
        self.core = core
        self.texts = core.texts

    # ------------------------------------------------------------------ forms

    async def new_event_form(self) -> EventForm | Reply:
        """The prefilled form for a new event, or a Reply explaining why no event can be created right now."""
        async with self.core.database.transaction() as repo:
            refusal = await self._refuse_new_event(repo)
            if refusal is not None:
                return refusal

        if not self.core.has_event:
            # The registration starts right away unless the moderation enters something else.
            timezone = self.core.config.timezone
            return EventForm(
                name=f"Weihnachten {datetime.now(timezone).year}", registration=format_moment(int(time.time()), timezone)
            )

        # Suggest the dates of the last event, one year (or as many as needed) later:
        previous = self.core.event
        timezone = self.core.config.timezone
        years = 1
        while shift_years(previous.assignment, years, timezone) <= time.time():
            years += 1
        name = previous.name
        for _ in range(years):
            name = next_event_name(name)
        return self._form_for(
            replace(
                previous,
                name=name,
                registration=shift_years(previous.registration, years, timezone),
                assignment=shift_years(previous.assignment, years, timezone),
            )
        )

    def edit_event_form(self) -> EventForm | Reply:
        if not self.core.has_event:
            return Reply(self.texts.moderationNoEvent)
        return self._form_for(self.core.event)

    def _form_for(self, event: WichtelEvent) -> EventForm:
        timezone = self.core.config.timezone
        return EventForm(
            name=event.name,
            registration=format_moment(event.registration, timezone),
            assignment=format_moment(event.assignment, timezone),
        )

    # ------------------------------------------------------------------ submitting

    async def create_event(self, form: EventForm) -> EventFormResult:
        async with self.core.write_lock, self.core.database.transaction() as repo:
            refusal = await self._refuse_new_event(repo)
            if refusal is not None:
                return EventFormResult(refusal, False, form)

            parsed = self._parse(form)
            if isinstance(parsed, str):
                return EventFormResult(Reply(parsed), False, form)
            name, registration, assignment = parsed
            if assignment <= time.time():
                return EventFormResult(Reply(self.texts.eventAssignmentInPast), False, form)

            if await repo.get_event_by_name(name) is not None:
                return EventFormResult(Reply(render(self.texts.eventNameTaken, name=name)), False, form)

            event = await repo.create_event(name, registration, assignment)
            self.core.set_event(event)

        return EventFormResult(self._confirmation("eventCreated"), True, form)

    async def update_event(self, form: EventForm) -> EventFormResult:
        if not self.core.has_event:
            return EventFormResult(Reply(self.texts.moderationNoEvent), False, form)

        async with self.core.write_lock, self.core.database.transaction() as repo:
            event = await repo.session.get(Event, self.core.current_event_id)
            assert event is not None

            parsed = self._parse(form)
            if isinstance(parsed, str):
                return EventFormResult(Reply(parsed), False, form)
            name, registration, assignment = parsed

            # The form shows whole minutes; an untouched field keeps the stored value:
            old_registration = int(event.registration_at.timestamp())
            old_assignment = int(event.assignment_at.timestamp())
            if _same_minute(registration, old_registration):
                registration = old_registration
            if _same_minute(assignment, old_assignment):
                assignment = old_assignment

            times_changed = (registration, assignment) != (old_registration, old_assignment)
            if times_changed and event.registration_closed_at is not None:
                return EventFormResult(Reply(self.texts.eventTimesLocked), False, form)
            if assignment != old_assignment and assignment <= time.time():
                return EventFormResult(Reply(self.texts.eventAssignmentInPast), False, form)

            other = await repo.get_event_by_name(name)
            if other is not None and other.id != event.id:
                return EventFormResult(Reply(render(self.texts.eventNameTaken, name=name)), False, form)

            # A postponed deadline gets its own reminder (if the reminder for the old one was already sent):
            reminder_reset = False
            if assignment > old_assignment and event.registration_reminder_sent_at is not None:
                event.registration_reminder_sent_at = None
                reminder_reset = True

            await repo.update_event(event, name, registration, assignment)
            self.core.set_event(event)

        reply = self._confirmation("eventUpdated")
        if reminder_reset:
            reply = Reply(f"{reply.text}\n\n{self.texts.eventReminderReset}")
        return EventFormResult(reply, True, form)

    # ------------------------------------------------------------------ completing

    def completion_question(self) -> Reply:
        """The question shown before completing the event (it cannot be undone)."""
        event = self.core.event
        if event.phase is EventPhase.ENDED:
            return Reply(render(self.texts.eventAlreadyEnded, currentEventName=event.name))
        text_key = "eventEndQuestionDuringRegistration" if event.phase is EventPhase.REGISTRATION else "eventEndQuestion"
        return Reply(render(self.texts[text_key], currentEventName=event.name))

    async def end_event(self) -> Reply:
        async with self.core.write_lock, self.core.database.transaction() as repo:
            event = await repo.session.get(Event, self.core.current_event_id)
            assert event is not None
            if event.ended_at is not None:
                return Reply(render(self.texts.eventAlreadyEnded, currentEventName=event.name))
            event.ended_at = utc_now()
            await repo.session.flush()
            self.core.set_event(event)
            return Reply(render(self.texts.eventEnded, currentEventName=event.name))

    # ------------------------------------------------------------------ helpers

    async def _refuse_new_event(self, repo) -> Reply | None:
        if not self.core.has_event:
            return None
        current = self.core.event
        if current.phase is EventPhase.ENDED:
            return None
        participants = await repo.count_participations(current.id)
        if participants == 0:
            return None  # Nobody would be left behind; the unused event simply stays in the history.
        return Reply(render(self.texts.eventStillRunning, currentEventName=current.name, contactCount=participants))

    def _parse(self, form: EventForm) -> tuple[str, int, int] | str:
        """The parsed input, or an error text."""
        name = " ".join(form.name.split())
        if not name:
            return self.texts.eventNameEmpty

        moments: list[int] = []
        for label, value in (
            (self.texts.eventFieldRegistration, form.registration),
            (self.texts.eventFieldAssignment, form.assignment),
        ):
            moment = parse_moment(value, self.core.config.timezone)
            if moment is None:
                return render(self.texts.eventInvalidDate, field=label, value=value.strip() or "–")
            moments.append(moment)

        registration, assignment = moments
        if not registration < assignment:
            return self.texts.eventInvalidOrder
        return name, registration, assignment

    def _confirmation(self, text_key: str) -> Reply:
        event = self.core.event
        schedule = render(
            self.texts.eventSchedule,
            registration=discord_time(event.registration, "F"),
            registrationRelative=discord_time(event.registration, "R"),
            assignment=discord_time(event.assignment, "F"),
            assignmentRelative=discord_time(event.assignment, "R"),
        )
        return Reply(render(self.texts[text_key], currentEventName=event.name, schedule=schedule))


def _same_minute(first: int, second: int) -> bool:
    return first // 60 == second // 60


def discord_time(unix_time: int, style: str) -> str:
    """A Discord timestamp: every reader sees it in their own time zone and language."""
    return f"<t:{unix_time}:{style}>"
