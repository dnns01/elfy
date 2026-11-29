"""The schedule of a Wichtel event and parsing of the date/time input of the moderation."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from zoneinfo import ZoneInfo


class EventPhase(Enum):
    WAITING = "waiting"
    REGISTRATION = "registration"
    WICHTELN = "wichteln"
    ENDED = "ended"


@dataclass(frozen=True)
class WichtelEvent:
    id: int
    name: str
    registration: int
    """Unix time at which the registration phase starts."""
    assignment: int
    """Unix time of the registration deadline: the registration is closed and the assignment phase starts."""
    registration_closed: int | None = None
    """Unix time at which the registration was actually closed (at the deadline or earlier by the moderation)."""
    ended: int | None = None
    """Unix time at which the moderation completed the event (/orga event-abschliessen), None while it runs."""

    def phase_at(self, unix_time: float) -> EventPhase:
        if self.ended is not None:
            return EventPhase.ENDED
        if unix_time < self.registration:
            return EventPhase.WAITING
        if unix_time < self.assignment and self.registration_closed is None:
            return EventPhase.REGISTRATION
        return EventPhase.WICHTELN

    @property
    def phase(self) -> EventPhase:
        return self.phase_at(time.time())


MOMENT_FORMAT = "%d.%m.%Y %H:%M"
"""The format in which the moderation enters (and is shown) event times, e.g. ``01.12.2027 18:00``."""

_MOMENT_PATTERNS = (
    # 1.12.2027 18:00, 01.12.2027, 18.00 Uhr – the time is optional and means midnight if missing.
    re.compile(
        r"(?P<day>\d{1,2})\.(?P<month>\d{1,2})\.(?P<year>\d{4})(?:,?\s+(?P<hour>\d{1,2})[:.](?P<minute>\d{2})(?:\s*Uhr)?)?"
    ),
    # 2027-12-01 18:00 / 2027-12-01T18:00
    re.compile(r"(?P<year>\d{4})-(?P<month>\d{1,2})-(?P<day>\d{1,2})(?:[\sT]+(?P<hour>\d{1,2}):(?P<minute>\d{2}))?"),
)


def parse_moment(text: str, timezone: ZoneInfo) -> int | None:
    """Parse a date (and time) in the given time zone into Unix time. None if it is not a valid date."""
    text = text.strip()
    for pattern in _MOMENT_PATTERNS:
        match = pattern.fullmatch(text)
        if match is None:
            continue
        parts = {key: int(value) for key, value in match.groupdict().items() if value is not None}
        try:
            moment = datetime(
                parts["year"], parts["month"], parts["day"], parts.get("hour", 0), parts.get("minute", 0), tzinfo=timezone
            )
        except ValueError:  # E.g. 31.02. or 25:00
            return None
        return int(moment.timestamp())
    return None


def format_moment(unix_time: int, timezone: ZoneInfo) -> str:
    return datetime.fromtimestamp(unix_time, tz=timezone).strftime(MOMENT_FORMAT)


def shift_years(unix_time: int, years: int, timezone: ZoneInfo) -> int:
    """The same local date and time some years later (29.02. becomes 28.02.)."""
    moment = datetime.fromtimestamp(unix_time, tz=timezone)
    try:
        shifted = moment.replace(year=moment.year + years)
    except ValueError:
        shifted = moment.replace(year=moment.year + years, day=28)
    return int(shifted.timestamp())


def next_event_name(name: str) -> str:
    """Suggest the name of the following event: "Weihnachten 2026" -> "Weihnachten 2027"."""
    years = list(re.finditer(r"\b(19|20)\d{2}\b", name))
    if not years:
        return name
    last = years[-1]
    return name[: last.start()] + str(int(last.group()) + 1) + name[last.end() :]
