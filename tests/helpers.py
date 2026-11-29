from __future__ import annotations

from conftest import Participant

ANALOGUE, DIGITAL, ALL, YES, NO = "Analog", "Digital", "Beides", "Ja", "Nein"


async def register(
    user: Participant,
    *,
    giver: str = DIGITAL,
    taker: str = DIGITAL,
    country: str = "Deutschland",
    international: str = NO,
    steam: str = "12345",
    user_exclusion: str = "-",
) -> None:
    """Run through the whole registration with the given answers."""
    await user.wichteln()
    await user.click("Registrieren")
    await user.click(YES)
    await user.click(giver)
    await user.click(taker)

    taker_analogue = taker in (ANALOGUE, ALL)
    taker_digital = taker in (DIGITAL, ALL)
    giver_analogue = giver in (ANALOGUE, ALL)

    if taker_analogue:
        await user.say(f"{user.info.display_name}\nWeihnachtsstraße 1\n12345 Nordpol")
    if taker_analogue or giver_analogue:
        await user.click(country)
    if taker_digital:
        await user.say(steam)
        await user.say(f"{user.info.username}@example.org")
    if giver_analogue:
        await user.click(international)
    await user.say("Bücher und Kekse")
    if taker_analogue:
        await user.say("keine")
    await user.say("Socken")
    await user.say(user_exclusion)
    await user.say("Ich mag Weihnachten.")

    assert "Du bist jetzt für das Wichteln" in user.text, user.text
