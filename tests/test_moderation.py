from __future__ import annotations

from helpers import ALL, ANALOGUE, DIGITAL, YES, register

from elfy.core.replies import menu_id
from elfy.domain.assignment import AssignmentResult
from elfy.domain.enums import ExclusionReason, State


async def registered_group(make_user, count: int = 4, **kwargs):
    users = [make_user(f"wichtel{i}") for i in range(count)]
    for user in users:
        await register(user, **kwargs)
    return users


async def test_status(app, make_user):
    await registered_group(make_user, 2)
    pending = make_user()
    await pending.wichteln()

    reply = await app.moderation.status()

    assert "Status des Wichtelns „Weihnachten Test“" in reply.text
    assert "Haben sich gemeldet: 3" in reply.text
    assert "Davon vollständig angemeldet: 2" in reply.text
    assert "Als Wichtelpate: analog 0, digital 2, beides 0" in reply.text


async def test_end_registration_resolves_user_exclusions(app, make_user):
    alice, bob = make_user("alice"), make_user("bob.builder")
    await register(bob)
    await register(alice, user_exclusion="@Bob.Builder\nunbekannt, alice")
    unfinished = make_user()
    await unfinished.wichteln()

    replies = await app.moderation.end_registration()

    assert "Teilnehmer in der Auslosung: 2" in replies[0].text
    assert "Gefundene Nutzerausschlüsse: 1" in replies[0].text
    assert "Alice (alice): unbekannt" in replies[1].text

    async with app.database.transaction() as repo:
        [exclusion] = await repo.get_exclusions(app.core.current_event_id)
        participations = await repo.get_participations(app.core.current_event_id, registered=True)
    assert (exclusion.giver_id, exclusion.taker_id, exclusion.reason) == (alice.id, bob.id, ExclusionReason.WISH)
    assert {p.state for p in participations} == {State.ASSIGNMENT}

    # Running it again does not duplicate the exclusions:
    await app.moderation.end_registration()
    async with app.database.transaction() as repo:
        assert len(await repo.get_exclusions(app.core.current_event_id)) == 1


async def test_participant_in_the_middle_of_a_change_is_included(app, make_user):
    users = await registered_group(make_user, 3)
    await users[0].click("Angaben ändern")
    await users[0].click("Wunschliste")

    replies = await app.moderation.end_registration()

    assert "Teilnehmer in der Auslosung: 3" in replies[0].text
    await users[0].say("Etwas Neues")  # The change cannot be finished anymore.
    assert "Mit einer Textnachricht kann ich hier nichts anfangen" in users[0].text


async def test_assignment_requires_participants(app):
    reply = await app.moderation.run_assignment()
    assert "mindestens drei" in reply.text


async def test_whole_event(app, make_user):
    users = await registered_group(make_user, 5, giver=ALL, taker=ALL, international=YES)
    await app.moderation.end_registration()

    reply = await app.moderation.run_assignment()
    assert "5 Wichtel wurden zugeordnet" in reply.text
    assert "bereits ausgelost" in (await app.moderation.run_assignment()).text

    listing = await app.moderation.list_assignments()
    assert listing.text.count("\n") == 5  # Headline + one line per pair.

    app.gateway.unreachable.add(users[4].id)
    replies = await app.moderation.distribute_profiles()
    assert "Verschickte Steckbriefe: 4" in replies[0].text
    assert "Wichtel4 (wichtel4)" in replies[1].text

    profile = app.gateway.take(users[0].id)[0]
    users[0].last = [profile]  # The menu buttons come with the profile.
    assert "die Auslosung ist vorbei" in profile.text
    assert "Anschrift" in [f.headline for f in profile.fields]
    assert "Steam-Freundschaftscode" not in [f.headline for f in profile.fields]
    assert [b.label for b in profile.buttons] == ["Wichtelpaten schreiben", "Wichtelkind schreiben", "Wichtelorga rufen"]

    # Redistributing only reaches the one that could not be reached before:
    app.gateway.unreachable.clear()
    replies = await app.moderation.distribute_profiles()
    assert "Verschickte Steckbriefe: 1" in replies[0].text
    for user in users[1:]:
        app.gateway.take(user.id)

    # Anonymous messages:
    async with app.database.transaction() as repo:
        relationship = await repo.get_relationship_as_giver(app.core.current_event_id, users[0].id)
    taker_id = relationship.taker_id

    await users[0].click("Wichtelkind schreiben")
    assert "Wichtelkind nicht weiß, wer du bist" in users[0].text
    await users[0].say("Hast du eine Packstation?")
    assert "Nachricht anonym weitergegeben" in users[0].text

    [relayed] = app.gateway.take(taker_id)
    assert relayed.fields[0].headline == "Von deinem Wichtelpaten"
    assert relayed.fields[0].text == "Hast du eine Packstation?"
    assert users[0].info.username not in relayed.text

    taker = next(u for u in users if u.id == taker_id)
    taker.last = [relayed]
    await taker.click("Wichtelpaten schreiben")
    await taker.say("Ja!")
    [answer] = app.gateway.take(users[0].id)
    assert answer.fields[0].headline == "Von deinem Wichtelkind"

    await users[0].click("Steckbrief meines Wichtelkindes")
    assert "noch einmal der Steckbrief deines Wichtelkindes" in users[0].text
    assert "Steckbrief meines Wichtelkindes" not in [b.label for b in users[0].last[0].buttons]

    # Steam friendship codes:
    replies = await app.moderation.distribute_steam_friendship_codes()
    assert "(Anzahl Codes: 5) ging an 5 Wichtel." in replies[0].text
    [codes] = app.gateway.take(users[1].id)
    assert "12345 (Wichtel0)" in codes.text


async def test_relay_failure_is_reported(app, make_user):
    users = await registered_group(make_user, 3, giver=DIGITAL, taker=DIGITAL)
    await app.moderation.end_registration()
    await app.moderation.run_assignment()
    await app.moderation.distribute_profiles()
    for user in users:
        app.gateway.take(user.id)

    async with app.database.transaction() as repo:
        relationship = await repo.get_relationship_as_giver(app.core.current_event_id, users[0].id)
    app.gateway.unreachable.add(relationship.taker_id)

    await users[0].click("", custom_id=menu_id("writeOwnGiftTaker"))
    await users[0].say("Hallo")

    assert "nicht zustellen" in users[0].last[-1].text


async def test_impossible_assignment_reports_reason(app, make_user):
    await register(make_user(), giver=ANALOGUE, taker=ANALOGUE, country="Deutschland")
    await register(make_user(), giver=ANALOGUE, taker=ANALOGUE, country="Schweiz")
    await register(make_user(), giver=DIGITAL, taker=DIGITAL)
    await app.moderation.end_registration()

    reply = await app.moderation.run_assignment()

    assert "fehlgeschlagen" in reply.text
    assert "kein passendes Wichtelkind" in reply.text


async def test_filler_words_do_not_count_towards_exclusion_limit(app, make_user):
    friends = [make_user(name) for name in ("max123", "erika", "otto", "paula")]
    for friend in friends:
        await register(friend)
    alice = make_user("alice")
    await register(alice, user_exclusion="Bitte nicht max123, auch nicht @Erika und otto.\npaula\nDanke")

    replies = await app.moderation.end_registration()

    async with app.database.transaction() as repo:
        excluded = {e.taker_id for e in await repo.get_exclusions(app.core.current_event_id) if e.giver_id == alice.id}
    # The filler words do not count, the limit of three is reached with otto -> paula is ignored:
    assert excluded == {friends[0].id, friends[1].id, friends[2].id}
    assert "alice (alice): bitte" in replies[1].text.casefold()
    assert "paula" not in replies[1].text


async def test_trial_run_during_the_registration(app, make_user):
    users = await registered_group(make_user, 4, giver=ALL, taker=ALL, international=YES)
    await register(make_user("niemand"), user_exclusion=f"{users[0].info.username} unbekannt123")

    reply = await app.moderation.simulate_assignment()

    assert "Eine Auslosung ist möglich: 5 Wichtel" in reply.text
    assert "alle Regeln erfüllt" in reply.text
    assert "Die Anmeldung läuft noch" in reply.text and "nicht zuordenbare Namen: 1" in reply.text
    assert "→" not in reply.text  # No pairs are revealed.

    # Nothing has been stored or changed:
    async with app.database.transaction() as repo:
        event_id = app.core.current_event_id
        assert not await repo.has_relationships(event_id)
        assert await repo.get_exclusions(event_id) == []
    assert app.core.event.registration_closed is None


async def test_trial_run_after_closing_uses_the_real_input(app, make_user):
    await register(make_user(), giver=ANALOGUE, taker=ANALOGUE, country="Deutschland")
    await register(make_user(), giver=ANALOGUE, taker=ANALOGUE, country="Schweiz")
    await register(make_user(), giver=DIGITAL, taker=DIGITAL)
    await app.moderation.end_registration()

    reply = await app.moderation.simulate_assignment()
    assert "keine Auslosung möglich" in reply.text and "kein passendes Wichtelkind" in reply.text
    assert "Anmeldung läuft noch" not in reply.text


async def test_trial_run_after_the_assignment(app, make_user):
    await registered_group(make_user, 3)
    await app.moderation.end_registration()
    await app.moderation.run_assignment()
    assert "bereits ausgelost" in (await app.moderation.simulate_assignment()).text


async def test_assignment_reports_the_check(app, make_user):
    await registered_group(make_user, 4, giver=ALL, taker=ALL, international=YES)
    await app.moderation.end_registration()

    reply = await app.moderation.run_assignment()

    assert "Unabhängig geprüft: alle Regeln erfüllt" in reply.text
    assert "Paare aus früheren Events: 0" in reply.text


async def test_rule_violation_is_not_stored(app, make_user, monkeypatch):
    users = await registered_group(make_user, 4)
    await app.moderation.end_registration()
    ids = [user.id for user in users]
    # A broken solver that produces direct swaps:
    broken = AssignmentResult(pairs={ids[0]: ids[1], ids[1]: ids[0], ids[2]: ids[3], ids[3]: ids[2]}, score=0)
    monkeypatch.setattr("elfy.core.moderation.assign", lambda *args, **kwargs: broken)

    reply = await app.moderation.run_assignment()

    assert "wurde deshalb nicht gespeichert" in reply.text and "direkter Tausch" in reply.text
    async with app.database.transaction() as repo:
        assert not await repo.has_relationships(app.core.current_event_id)
