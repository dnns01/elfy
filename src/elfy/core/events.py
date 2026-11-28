"""Creating and changing events (``/orga event-anlegen`` and ``/orga event-bearbeiten``).

The current event is always the most recently created one. A new event can only be created when the current
one is over (or nobody has joined it yet), so participants can never be "lost" in an event nobody looks at.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import datetime

from elfy.core.context import Core
from elfy.core.replies import Reply
from elfy.db.models import Event
from elfy.domain.event import EventPhase, WichtelEvent, format_moment, next_event_name, parse_moment, shift_years
from elfy.texts import render


@dataclass(frozen=True)
class EventForm:
    """The (raw, unparsed) input of the event form."""

    name: str = ""
    registration: str = ""
    assignment: str = ""
    end: str = ""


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
        years = 1
        while shift_years(previous.end, years, self.core.config.timezone) <= time.time():
            years += 1
        name = previous.name
        for _ in range(years):
            name = next_event_name(name)
        return self._form_for(
            replace(
                previous,
                name=name,
                registration=shift_years(previous.registration, years, self.core.config.timezone),
                assignment=shift_years(previous.assignment, years, self.core.config.timezone),
                end=shift_years(previous.end, years, self.core.config.timezone),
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
            end=format_moment(event.end, timezone),
        )

    # ------------------------------------------------------------------ submitting

    async def create_event(self, form: EventForm) -> EventFormResult:
        async with self.core.write_lock, self.core.database.transaction() as repo:
            refusal = await self._refuse_new_event(repo)
            if refusal is not None:
                return EventFormResult(refusal, False, form)

            parsed = self._parse(form, require_future_end=True)
            if isinstance(parsed, str):
                return EventFormResult(Reply(parsed), False, form)
            name, registration, assignment, end = parsed

            if await repo.get_event_by_name(name) is not None:
                return EventFormResult(Reply(render(self.texts.eventNameTaken, name=name)), False, form)

            event = await repo.create_event(name, registration, assignment, end)
            self.core.set_event(event)

        return EventFormResult(self._confirmation("eventCreated"), True, form)

    async def update_event(self, form: EventForm) -> EventFormResult:
        if not self.core.has_event:
            return EventFormResult(Reply(self.texts.moderationNoEvent), False, form)

        async with self.core.write_lock, self.core.database.transaction() as repo:
            event = await repo.session.get(Event, self.core.current_event_id)
            assert event is not None

            parsed = self._parse(form, require_future_end=False)
            if isinstance(parsed, str):
                return EventFormResult(Reply(parsed), False, form)
            name, registration, assignment, end = parsed

            other = await repo.get_event_by_name(name)
            if other is not None and other.id != event.id:
                return EventFormResult(Reply(render(self.texts.eventNameTaken, name=name)), False, form)

            await repo.update_event(event, name, registration, assignment, end)
            self.core.set_event(event)

        return EventFormResult(self._confirmation("eventUpdated"), True, form)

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
        return Reply(
            render(
                self.texts.eventStillRunning,
                currentEventName=current.name,
                contactCount=participants,
                end=_discord_time(current.end, "F"),
            )
        )

    def _parse(self, form: EventForm, *, require_future_end: bool) -> tuple[str, int, int, int] | str:
        """The parsed input, or an error text."""
        name = " ".join(form.name.split())
        if not name:
            return self.texts.eventNameEmpty

        moments: list[int] = []
        for label, value in (
            (self.texts.eventFieldRegistration, form.registration),
            (self.texts.eventFieldAssignment, form.assignment),
            (self.texts.eventFieldEnd, form.end),
        ):
            moment = parse_moment(value, self.core.config.timezone)
            if moment is None:
                return render(self.texts.eventInvalidDate, field=label, value=value.strip() or "–")
            moments.append(moment)

        registration, assignment, end = moments
        if not registration < assignment < end:
            return self.texts.eventInvalidOrder
        if require_future_end and end <= time.time():
            return self.texts.eventEndInPast
        return name, registration, assignment, end

    def _confirmation(self, text_key: str) -> Reply:
        event = self.core.event
        schedule = render(
            self.texts.eventSchedule,
            registration=_discord_time(event.registration, "F"),
            registrationRelative=_discord_time(event.registration, "R"),
            assignment=_discord_time(event.assignment, "F"),
            assignmentRelative=_discord_time(event.assignment, "R"),
            end=_discord_time(event.end, "F"),
            endRelative=_discord_time(event.end, "R"),
        )
        return Reply(render(self.texts[text_key], currentEventName=event.name, schedule=schedule))


def _discord_time(unix_time: int, style: str) -> str:
    """A Discord timestamp: every reader sees it in their own time zone and language."""
    return f"<t:{unix_time}:{style}>"
