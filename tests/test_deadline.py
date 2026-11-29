from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest
from conftest import build_app, make_config
from helpers import DIGITAL, YES, register

from elfy.core.deadline import DeadlineService
from elfy.domain.enums import State
from elfy.domain.event import EventPhase, format_moment

HOUR = 3600


@pytest.fixture
def deadline(app) -> DeadlineService:
    return DeadlineService(app.core, app.dialog, app.moderation)


async def people(make_user):
    """A registered participant, one in the middle of the questionnaire, one who has only clicked /wichteln,
    and one who has seen the introduction but not confirmed it yet."""
    registered, midway, contacted, introduced = (make_user(n) for n in ("fertig", "mittendrin", "nurkontakt", "intro"))
    await register(registered)
    await midway.wichteln()
    await midway.click("Registrieren")
    await midway.click(YES)
    await midway.click(DIGITAL)
    await contacted.wichteln()
    await introduced.wichteln()
    await introduced.click("Registrieren")
    return registered, midway, contacted, introduced


async def test_reminder_before_the_deadline(app, deadline, make_user):
    registered, midway, contacted, introduced = await people(make_user)
    gateway = app.gateway
    assignment = app.core.event.assignment

    await deadline.check(now=assignment - 25 * HOUR)
    assert gateway.direct == [] and gateway.moderation == []

    await deadline.check(now=assignment - 23 * HOUR)
    [summary] = gateway.moderation
    assert f"<t:{assignment}:R>" in summary.text
    assert "Vollständig angemeldet: 1" in summary.text
    assert "Noch mitten in der Anmeldung (per Direktnachricht erinnert): 2" in summary.text

    # Only the unfinished registrations are reminded, each with their current question to continue right there:
    reminder, question = gateway.take(midway.id)
    assert "noch nicht abgeschlossen" in reminder.text and f"<t:{assignment}:F>" in reminder.text
    assert any(button.label == DIGITAL for button in question.buttons)
    midway.last = [question]
    await midway.click(DIGITAL)  # The prompt works like the original one.
    assert midway.text

    reminder, introduction = gateway.take(introduced.id)
    assert any(button.label == "Ja" for button in introduction.buttons)
    assert gateway.take(registered.id) == [] and gateway.take(contacted.id) == []

    # Only once:
    gateway.moderation.clear()
    await deadline.check(now=assignment - 22 * HOUR)
    assert gateway.direct == [] and gateway.moderation == []


async def test_closing_at_the_deadline(app, deadline, make_user):
    registered, midway, contacted, introduced = await people(make_user)
    gateway = app.gateway
    assignment = app.core.event.assignment

    # E.g. the bot was offline during the reminder time and comes back after the deadline: it is simply closed.
    await deadline.check(now=assignment + 10 * HOUR)

    texts = [reply.text for reply in gateway.moderation]
    assert "Anmeldeschluss ist erreicht" in texts[0]
    assert any("Teilnehmer in der Auslosung: 1" in text for text in texts)
    assert any("Nicht abgeschlossene Anmeldungen: 2." in text for text in texts)
    assert app.core.event.phase is EventPhase.WICHTELN

    for user in (midway, introduced):
        [notice] = gateway.take(user.id)
        assert "dieses Mal leider nicht dabei" in notice.text
    assert gateway.take(registered.id) == [] and gateway.take(contacted.id) == []

    # Too late for the unfinished ones; the registered one is in the assignment:
    await midway.say("Noch eine Antwort")
    assert "Die Anmeldung ist leider schon vorbei" in midway.text
    async with app.database.transaction() as repo:
        participation = await repo.get_participation(app.core.current_event_id, registered.id)
        assert participation.state is State.ASSIGNMENT

    gateway.moderation.clear()
    await deadline.check(now=assignment + 11 * HOUR)
    assert gateway.moderation == [] and gateway.direct == []


async def test_closing_manually_notifies_unfinished_registrations_once(app, make_user):
    registered, midway, contacted, introduced = await people(make_user)

    replies = await app.moderation.end_registration()
    assert any("Nicht abgeschlossene Anmeldungen: 2." in reply.text for reply in replies)
    assert len(app.gateway.take(midway.id)) == 1

    again = await app.moderation.end_registration()  # E.g. after fixing exclusions.
    assert not any("Nicht abgeschlossene Anmeldungen" in reply.text for reply in again)
    assert app.gateway.take(midway.id) == []


async def test_postponed_deadline_gets_a_new_reminder(app, deadline, make_user):
    _, midway, _, _ = await people(make_user)
    assignment = app.core.event.assignment
    timezone = app.core.config.timezone

    await deadline.check(now=assignment - 23 * HOUR)
    assert len(app.gateway.take(midway.id)) == 2
    app.gateway.direct.clear()

    # Brought forward: no new reminder.
    form = app.events.edit_event_form()
    earlier = await app.events.update_event(replace(form, assignment=format_moment(assignment - 2 * HOUR, timezone)))
    assert earlier.success and "Erinnerung" not in earlier.reply.text

    # Postponed by a week: the reminder is sent again before the new deadline.
    later = assignment + 7 * 24 * HOUR
    result = await app.events.update_event(replace(form, assignment=format_moment(later, timezone)))
    assert result.success and "Erinnerung verschicke ich" in result.reply.text
    new_deadline = app.core.event.assignment

    await deadline.check(now=assignment)  # The old deadline is not relevant any more.
    assert app.gateway.direct == [] and app.core.event.phase is EventPhase.REGISTRATION
    await deadline.check(now=new_deadline - 23 * HOUR)
    reminder, _ = app.gateway.take(midway.id)
    assert f"<t:{new_deadline}:F>" in reminder.text


async def test_reminder_can_be_disabled(texts, make_user):
    config = replace(make_config(), registration_reminder_hours=0)
    app = await build_app(config, texts)
    try:
        await DeadlineService(app.core, app.dialog, app.moderation).check(now=app.core.event.assignment - HOUR)
        assert app.gateway.moderation == []
    finally:
        await app.database.close()


async def test_completed_event_is_left_alone(app, deadline):
    await app.events.end_event()
    await deadline.check(now=app.core.event.assignment + HOUR)
    assert app.gateway.moderation == []


async def test_without_event(texts):
    app = await build_app(make_config(), texts, event=None)
    try:
        await DeadlineService(app.core, app.dialog, app.moderation).check(now=datetime.now().timestamp())
    finally:
        await app.database.close()
