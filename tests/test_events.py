from __future__ import annotations

import time
from dataclasses import replace
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from conftest import Participant, build_app, make_config
from helpers import YES, register

from elfy.core.context import NoEventError, UserInfo
from elfy.core.events import EventForm
from elfy.core.replies import Reply
from elfy.domain.event import EventPhase, next_event_name, parse_moment, shift_years

BERLIN = ZoneInfo("Europe/Berlin")
NEXT_YEAR = datetime.now(BERLIN).year + 1


def form(
    name: str = f"Weihnachten {NEXT_YEAR}",
    registration: str = f"01.11.{NEXT_YEAR} 18:00",
    assignment: str = f"01.12.{NEXT_YEAR} 18:00",
) -> EventForm:
    return EventForm(name, registration, assignment)


@pytest.fixture
async def empty_app(texts):
    application = await build_app(make_config(), texts, event=None)
    yield application
    await application.database.close()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("01.12.2027 18:00", datetime(2027, 12, 1, 18, 0, tzinfo=BERLIN)),
        ("1.12.2027 9:05", datetime(2027, 12, 1, 9, 5, tzinfo=BERLIN)),
        ("01.12.2027, 18.00 Uhr", datetime(2027, 12, 1, 18, 0, tzinfo=BERLIN)),
        ("01.12.2027", datetime(2027, 12, 1, 0, 0, tzinfo=BERLIN)),
        ("2027-12-01 18:00", datetime(2027, 12, 1, 18, 0, tzinfo=BERLIN)),
        ("01.07.2027 18:00", datetime(2027, 7, 1, 18, 0, tzinfo=BERLIN)),  # Summer time.
    ],
)
def test_parse_moment(text, expected):
    assert parse_moment(text, BERLIN) == int(expected.timestamp())


@pytest.mark.parametrize("text", ["", "morgen", "31.02.2027 18:00", "01.12.2027 25:00", "01.12.27 18:00"])
def test_parse_moment_rejects_invalid_input(text):
    assert parse_moment(text, BERLIN) is None


def test_suggestion_helpers():
    assert next_event_name("Weihnachten 2026") == "Weihnachten 2027"
    assert next_event_name("Wichteln 2026/2027") == "Wichteln 2026/2028"
    assert next_event_name("Sommerwichteln") == "Sommerwichteln"
    leap = int(datetime(2028, 2, 29, 12, 0, tzinfo=BERLIN).timestamp())
    assert shift_years(leap, 1, BERLIN) == int(datetime(2029, 2, 28, 12, 0, tzinfo=BERLIN).timestamp())


async def test_without_event(empty_app):
    user = Participant(empty_app, UserInfo(1, "anna", "Anna"))
    assert "kein Wichteln geplant" in await user.wichteln()
    await user.say("Hallo")
    assert "kein Wichteln geplant" in user.text

    with pytest.raises(NoEventError):
        await empty_app.moderation.status()
    assert isinstance(empty_app.events.edit_event_form(), Reply)

    suggestion = await empty_app.events.new_event_form()
    assert isinstance(suggestion, EventForm)
    assert suggestion.name == f"Weihnachten {NEXT_YEAR - 1}"
    assert abs(parse_moment(suggestion.registration, BERLIN) - time.time()) < 120  # Now.
    assert suggestion.assignment == ""


async def test_create_event(empty_app):
    result = await empty_app.events.create_event(form())

    assert result.success
    assert f"Das Wichteln „Weihnachten {NEXT_YEAR}“ ist angelegt" in result.reply.text
    registration = parse_moment(f"01.11.{NEXT_YEAR} 18:00", BERLIN)
    assert f"<t:{registration}:F>" in result.reply.text
    assert empty_app.core.event.name == f"Weihnachten {NEXT_YEAR}"
    assert empty_app.core.event.phase is EventPhase.WAITING

    # Created events survive a restart:
    restarted = await build_app(make_config(), empty_app.core.texts, database=empty_app.database, event=None)
    assert restarted.core.event == empty_app.core.event


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"name": "  "}, "braucht einen Namen"),
        ({"registration": "1. November"}, "„1. November“ ist bei „Anmeldestart“ kein gültiges Datum"),
        ({"assignment": ""}, "„–“ ist bei „Anmeldeschluss“ kein gültiges Datum"),
        ({"assignment": f"01.10.{NEXT_YEAR} 18:00"}, "nach dem Anmeldestart"),
        ({"registration": "01.11.2020 18:00", "assignment": "01.12.2020 18:00"}, "Vergangenheit"),
    ],
)
async def test_create_event_validation(empty_app, kwargs, message):
    result = await empty_app.events.create_event(form(**kwargs))

    assert not result.success
    assert message in result.reply.text
    assert result.form == form(**kwargs)  # For opening the form again.
    assert not empty_app.core.has_event


async def test_running_event_with_participants_blocks_a_new_one(app, make_user):
    # Nobody joined yet: a new event may replace it.
    assert isinstance(await app.events.new_event_form(), EventForm)

    await make_user().wichteln()

    refusal = await app.events.new_event_form()
    assert isinstance(refusal, Reply)
    assert "läuft noch" in refusal.text
    result = await app.events.create_event(form())
    assert not result.success
    assert app.core.event.name == "Weihnachten Test"


async def test_name_must_be_unique(app):
    await app.events.update_event(app.events.edit_event_form())  # Unchanged name of the same event is fine.
    result = await app.events.create_event(form(name="Weihnachten  Test"))  # Whitespace is normalised.
    assert not result.success
    assert "bereits ein Event" in result.reply.text


async def test_edit_event(app):
    current = app.events.edit_event_form()
    assert isinstance(current, EventForm)
    assert current.name == "Weihnachten Test"

    later = f"01.12.{NEXT_YEAR} 18:00"
    result = await app.events.update_event(EventForm("Weihnachten Test!", current.registration, later))

    assert result.success
    assert "wurde geändert" in result.reply.text
    assert app.core.event.name == "Weihnachten Test!"
    assert app.core.event.assignment == parse_moment(later, BERLIN)


async def test_deadline_cannot_be_moved_into_the_past(app):
    current = app.events.edit_event_form()
    a_minute_ago = datetime.fromtimestamp(time.time() - 60, BERLIN).strftime("%d.%m.%Y %H:%M")
    result = await app.events.update_event(replace(current, assignment=a_minute_ago))
    assert not result.success
    assert "/orga anmeldung-beenden" in result.reply.text


async def test_times_are_locked_after_the_registration_is_closed(app):
    await app.moderation.end_registration()
    current = app.events.edit_event_form()

    result = await app.events.update_event(replace(current, assignment=f"01.12.{NEXT_YEAR} 18:00"))
    assert not result.success
    assert "nicht mehr ändern" in result.reply.text

    renamed = await app.events.update_event(replace(current, name="Weihnachten Umbenannt"))
    assert renamed.success
    assert app.core.event.name == "Weihnachten Umbenannt"


async def test_end_event(app, make_user):
    await make_user().wichteln()
    assert "Anmeldung für „Weihnachten Test“ läuft noch" in app.events.completion_question().text

    ended = await app.events.end_event()
    assert "ist abgeschlossen" in ended.text
    assert app.core.event.phase is EventPhase.ENDED
    assert "bereits abgeschlossen" in (await app.events.end_event()).text
    assert "bereits abgeschlossen" in app.events.completion_question().text

    # Completed events stay completed after a restart, and new registrations are refused:
    restarted = await build_app(make_config(), app.core.texts, database=app.database, event=None)
    assert restarted.core.event.phase is EventPhase.ENDED
    assert "Die Anmeldung ist leider schon vorbei" in await make_user().wichteln()


async def test_next_year(app, make_user):
    users = [make_user(f"wichtel{i}") for i in range(3)]
    for user in users:
        await register(user)
    await app.moderation.end_registration()
    await app.moderation.run_assignment()
    assert "event-abschliessen" in (await app.events.new_event_form()).text

    # After unpacking, the moderation completes the event:
    assert "nach dem gemeinsamen Auspacken" in app.events.completion_question().text
    await app.events.end_event()

    # The suggestion for the next event is based on the last one:
    suggestion = await app.events.new_event_form()
    assert isinstance(suggestion, EventForm)
    assert parse_moment(suggestion.assignment, BERLIN) > time.time()
    assert suggestion.name == "Weihnachten Test"  # No year in the name, nothing to count up.

    now = datetime.now(BERLIN)
    started = now.replace(year=now.year - 1).strftime("%d.%m.%Y %H:%M")
    result = await app.events.create_event(form(name="Weihnachten Nächstes Jahr", registration=started))
    assert result.success

    user = users[0]
    await user.wichteln()
    assert "Schön, dass du beim Wichteln „Weihnachten Nächstes Jahr“" in user.text
    await user.click("Registrieren")
    await user.click(YES)
    # Last year's answers are offered again:
    assert any(b.label == "Beibehalten (Digital)" for b in user.last[0].buttons)

    async with app.database.transaction() as repo:
        assert len(await repo.get_past_pairs(app.core.current_event_id)) == 3
