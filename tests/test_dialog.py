from __future__ import annotations

import pytest
from conftest import build_app, make_config, make_event
from helpers import ALL, ANALOGUE, DIGITAL, NO, YES, register

from elfy.core.dialog import Incoming
from elfy.core.replies import menu_id, parse_component_id
from elfy.domain.enums import GiftType, State


async def participation_and_info(app, user):
    async with app.database.transaction() as repo:
        participation = await repo.get_participation(app.core.current_event_id, user.id)
        info = await repo.get_information(user.id)
    return participation, info


async def test_wichteln_sends_direct_message(app, make_user):
    user = make_user()
    answer = await user.wichteln()

    assert "Ich habe dir eine Direktnachricht geschickt" in answer
    assert "Registrieren" in user.text
    assert [b.label for b in user.last[0].buttons] == ["Registrieren", "Wichtelorga rufen"]


async def test_wichteln_without_direct_messages(app, make_user):
    user = make_user()
    app.gateway.unreachable.add(user.id)

    answer = await user.wichteln()

    assert "Direktnachrichten" in answer


async def test_first_direct_message_starts_contact(app, make_user):
    user = make_user()
    await user.say("Hallo")

    assert "Schön, dass du beim Wichteln „Weihnachten Test“ mitmachen möchtest" in user.text


async def test_full_digital_registration(app, make_user):
    user = make_user("alice")
    await user.wichteln()
    await user.click("Registrieren")
    assert "Alles klar?" in user.text

    await user.click(YES)
    assert "lieber digital" in user.text
    await user.click(DIGITAL)
    await user.click(DIGITAL)
    assert "Freundschaftscode" in user.text

    await user.say("kein code")
    assert "Das sieht nicht nach einem Steam-Freundschaftscode aus" in user.text

    await user.say("  987654 ")
    assert "auf anderen Wegen als über Steam" in user.text
    await user.say("alice@example.org")
    assert "Worüber würdest du dich freuen?" in user.text  # No international question for digital givers.
    await user.say("Spiele")
    assert "auf gar keinen Fall" in user.text  # No allergy question for digital takers.
    await user.say("Horror")
    await user.say("-")
    await user.say("Hallo Welt!")

    assert "Du bist jetzt für das Wichteln „Weihnachten Test“ angemeldet" in user.text
    profile = user.last[-1]
    headlines = [f.headline for f in profile.fields]
    assert "Steam-Freundschaftscode" in headlines
    assert "Anschrift" not in headlines
    # The profile itself does not offer "Angaben anzeigen" again:
    assert [b.label for b in profile.buttons] == ["Angaben ändern", "Abmelden", "Wichtelorga rufen"]

    participation, info = await participation_and_info(app, user)
    assert participation.state is State.WAITING
    assert participation.is_registered
    assert info.steam_friendship_code == "987654"
    assert info.user_exclusion == ""
    assert info.address is None
    assert info.international_allowed is None


async def test_analogue_registration_asks_address_country_and_international(app, make_user):
    user = make_user()
    await register(user, giver=ANALOGUE, taker=ANALOGUE, country="Österreich", international=YES)

    _participation, info = await participation_and_info(app, user)
    assert info.gift_type_as_giver is GiftType.ANALOGUE
    assert info.country == "Österreich"
    assert info.international_allowed is True
    assert info.allergies == "keine"
    assert info.steam_friendship_code is None


async def test_country_is_asked_for_analogue_givers_with_digital_wish(app, make_user):
    user = make_user()
    await register(user, giver=ANALOGUE, taker=DIGITAL, country="Schweiz")

    _participation, info = await participation_and_info(app, user)
    assert info.country == "Schweiz"
    assert info.address is None


async def test_text_in_component_state_asks_to_click(app, make_user):
    user = make_user()
    await user.wichteln()
    await user.click("Registrieren")

    await user.say("ja")

    assert "brauche ich einen Klick" in user.last[0].text
    assert [b.label for b in user.last[1].buttons] == [YES, NO]


async def test_old_buttons_are_rejected(app, make_user):
    user = make_user()
    await user.wichteln()
    await user.click("Registrieren")
    old_prompt = user.last
    await user.click(YES)

    user.last = old_prompt
    await user.click(NO)

    assert "nicht mehr aktuell" in user.text
    participation, _ = await participation_and_info(app, user)
    assert participation.state is State.INFORMATION_GIFT_TYPE_AS_GIVER


async def test_too_long_answer(app, make_user):
    user = make_user()
    await user.wichteln()
    await user.click("Registrieren")
    await user.click(YES)
    await user.click(DIGITAL)
    await user.click(ANALOGUE)

    await user.say("x" * 1001)  # Address is a short answer (half the max message length).

    assert "1001 Zeichen" in user.text
    participation, _ = await participation_and_info(app, user)
    assert participation.state is State.INFORMATION_ADDRESS


async def test_change_single_answer_asks_newly_needed_questions(app, make_user):
    user = make_user()
    await register(user, giver=DIGITAL, taker=DIGITAL)

    await user.click("Angaben ändern")
    assert user.last[0].select is not None
    await user.click("Bewichtelungsart als Wichtelkind")
    await user.click(ANALOGUE)
    assert "echten Namen" in user.text  # Address is missing now.
    await user.say("Max Mustermann\nStraße 1")
    assert "In welchem Land" in user.text
    await user.click("Deutschland")
    # Allergies are needed now and missing, the remaining answers are kept:
    assert "Allergien" in user.text
    await user.say("Nüsse")

    assert "Deine Angaben wurden geändert" in user.text
    _participation, info = await participation_and_info(app, user)
    assert info.gift_type_as_taker is GiftType.ANALOGUE
    assert info.wish_list == "Bücher und Kekse"
    assert info.allergies == "Nüsse"


async def test_change_everything_with_keep_buttons(app, make_user):
    user = make_user()
    await register(user, giver=DIGITAL, taker=DIGITAL)

    await user.click("Angaben ändern")
    await user.click("Alles")
    assert any(b.label == "Beibehalten (Digital)" for b in user.last[0].buttons)
    await user.click("Beibehalten")
    await user.click("Beibehalten")
    assert "Freundschaftscode" in user.last[0].text
    assert "12345" in user.last[1].text  # The old value is shown.
    await user.click("Beibehalten")
    await user.click("Beibehalten")
    await user.say("Neue Wünsche")
    for _ in range(3):
        await user.click("Beibehalten")

    assert "Deine Angaben wurden geändert" in user.text
    _participation, info = await participation_and_info(app, user)
    assert info.wish_list == "Neue Wünsche"
    assert info.steam_friendship_code == "12345"


async def test_cancel_change(app, make_user):
    user = make_user()
    await register(user)

    await user.click("Angaben ändern")
    await user.click("Wunschliste")
    await user.click("Abbrechen")

    assert "abgebrochen" in user.text
    participation, info = await participation_and_info(app, user)
    assert participation.state is State.WAITING
    assert info.wish_list == "Bücher und Kekse"


async def test_cancel_change_still_requires_missing_answers(app, make_user):
    user = make_user()
    await register(user, giver=DIGITAL, taker=DIGITAL)

    await user.click("Angaben ändern")
    await user.click("Alles")
    await user.click(ALL)  # Giver: analogue possible now -> country + international needed.
    await user.click("Abbrechen")

    assert "In welchem Land" in user.text
    participation, _ = await participation_and_info(app, user)
    assert participation.state is State.INFORMATION_COUNTRY
    assert participation.single_edit


async def test_deregistration(app, make_user):
    user = make_user()
    await register(user)

    await user.click("Abmelden")
    await user.click(NO)
    assert "Puh" in user.text

    await user.click("Abmelden")
    await user.click(YES)
    assert "abgemeldet" in user.text

    participation, _ = await participation_and_info(app, user)
    assert participation.state is State.NEW
    assert not participation.is_registered


@pytest.mark.parametrize("text", ["Hilfe", "Registrieren", "Guten Morgen!", "irgendwas"])
async def test_text_without_open_question_shows_the_menu(app, make_user, text):
    user = make_user()
    await user.wichteln()

    await user.say(text)  # There are no typed commands.

    assert "Mit einer Textnachricht kann ich hier nichts anfangen" in user.text
    assert [b.label for b in user.last[0].buttons] == ["Registrieren", "Wichtelorga rufen"]
    participation, _ = await participation_and_info(app, user)
    assert participation.state is State.NEW


async def test_attachment_only_message(app, make_user):
    user = make_user()
    await user.wichteln()
    await user.click("Registrieren")
    await user.click(YES)
    await user.click(DIGITAL)
    await user.click(DIGITAL)
    state = (await participation_and_info(app, user))[0].state

    await app.dialog.handle(Incoming(user=user.info, attachment_only=True))
    user.last = app.gateway.take(user.id)

    assert "Die kann ich leider nicht speichern" in user.text
    assert (await participation_and_info(app, user))[0].state is state  # The question is still open.

    await user.say("Datei")  # Just text: an answer like any other.
    assert "Die kann ich leider nicht speichern" not in user.text


async def test_all_menu_buttons_have_an_action(app, make_user):
    users = [make_user(f"wichtel{i}") for i in range(3)]
    for user in users:
        await register(user)
    await app.moderation.end_registration()
    await app.moderation.run_assignment()

    keys = {parse_component_id(b.custom_id).action for b in app.dialog.wichtel_menu()}
    async with app.database.transaction() as repo:
        for state in (State.NEW, State.WAITING, State.ASSIGNMENT, State.WICHTELING):
            participation = await repo.get_participation(app.core.current_event_id, users[0].id)
            participation.state = state
            for button in app.dialog._menu_buttons(participation):
                keys.add(parse_component_id(button.custom_id).action)
                assert app.dialog._find_action(participation, parse_component_id(button.custom_id).action)
        await repo.session.rollback()
    assert "callMods" in keys


async def test_call_mods(app, make_user):
    user = make_user("bob")
    await user.wichteln()

    await user.click("Wichtelorga rufen")

    assert "ich habe der Wichtelorga Bescheid gegeben" in user.text
    [notice] = app.gateway.moderation
    assert notice.text == f"<@&200> Der Wichtel <@{user.id}> (Nutzername: bob) bittet um Hilfe."
    assert notice.mention_roles


async def test_call_mods_failure_is_reported_to_the_participant(app, make_user):
    user = make_user()
    await user.wichteln()
    app.gateway.moderation_unreachable = True

    await user.click("Wichtelorga rufen")

    assert "ich habe der Wichtelorga Bescheid gegeben" in user.last[0].text
    assert "nicht erreichen" in user.last[1].text


async def test_registration_too_early(texts, make_user):
    import time

    app = await build_app(make_config(), texts, event=make_event(registration=int(time.time()) + 3600))
    try:
        from conftest import Participant

        from elfy.core.context import UserInfo

        user = Participant(app, UserInfo(1, "early", "Early"))
        answer = await user.wichteln()
        assert "Die Anmeldung beginnt erst am" in answer
        assert user.last == []
    finally:
        await app.database.close()


async def test_closed_registration_blocks_unregistered(app, make_user):
    late = make_user()
    await late.wichteln()
    await late.click("Registrieren")

    await app.moderation.end_registration()

    await late.click(YES)
    assert "Die Anmeldung ist leider schon vorbei" in late.text

    newcomer = make_user()
    assert "vorbei" in await newcomer.wichteln()


@pytest.mark.parametrize("action", ["writeOwnGiftGiver", "showOwnTakerProfile"])
async def test_wichtel_actions_not_available_before_assignment(app, make_user, action):
    user = make_user()
    await register(user)
    await user.click("", custom_id=menu_id(action))  # An old button.
    assert "nicht mehr aktuell" in user.text


async def test_free_text_answers_are_never_commands(app, make_user):
    user = make_user()
    await user.wichteln()
    await user.click("Registrieren")
    await user.click(YES)
    await user.click(DIGITAL)
    await user.click(DIGITAL)
    await user.say("-")
    await user.say("-")

    await user.say("Hilfe")  # Wish list answer, not a command.

    _participation, info = await participation_and_info(app, user)
    assert info.wish_list == "Hilfe"
    assert "auf gar keinen Fall" in user.text


async def test_call_mods_works_during_free_text_question(app, make_user):
    user = make_user()
    await user.wichteln()
    await user.click("Registrieren")
    await user.click(YES)
    await user.click(DIGITAL)
    await user.click(DIGITAL)

    await user.click("Wichtelorga rufen")  # Every question has the button.

    assert "ich habe der Wichtelorga Bescheid gegeben" in user.text
    assert len(app.gateway.moderation) == 1
    _participation, info = await participation_and_info(app, user)
    assert info.steam_friendship_code is None  # Not stored as answer.
