"""The registration questionnaire as data.

Each question knows which state represents it, which information field it fills and when it is needed.
The order of ``QUESTIONS`` is the order in which they are asked.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from elfy.db.models import Information
from elfy.domain.enums import State


class Kind(Enum):
    TEXT = "text"
    GIFT_TYPE = "giftType"
    BOOL = "bool"
    COUNTRY = "country"


def _taker_analogue(info: Information) -> bool:
    return info.gift_type_as_taker is not None and info.gift_type_as_taker.includes_analogue


def _taker_digital(info: Information) -> bool:
    return info.gift_type_as_taker is not None and info.gift_type_as_taker.includes_digital


def _giver_analogue(info: Information) -> bool:
    return info.gift_type_as_giver is not None and info.gift_type_as_giver.includes_analogue


def _always(_info: Information) -> bool:
    return True


def is_valid_steam_friendship_code(value: str) -> bool:
    return re.fullmatch(r"\d+", value.strip()) is not None


@dataclass(frozen=True)
class Question:
    state: State
    field: str
    """Attribute name on the Information model."""
    kind: Kind
    text_key: str
    """Key of the question text in the texts file."""
    label_key: str
    """Key of the short field name in the values file (used in the change menu)."""
    needed: Callable[[Information], bool] = _always
    short: bool = False
    """Short answers are limited to half the maximum message length."""
    validate: Callable[[str], bool] | None = None
    invalid_text_key: str | None = None


QUESTIONS: tuple[Question, ...] = (
    Question(
        State.INFORMATION_GIFT_TYPE_AS_GIVER,
        "gift_type_as_giver",
        Kind.GIFT_TYPE,
        "informationGiftTypeAsGiver",
        "fieldGiftTypeAsGiver",
    ),
    Question(
        State.INFORMATION_GIFT_TYPE_AS_TAKER,
        "gift_type_as_taker",
        Kind.GIFT_TYPE,
        "informationGiftTypeAsTaker",
        "fieldGiftTypeAsTaker",
    ),
    Question(
        State.INFORMATION_ADDRESS, "address", Kind.TEXT, "informationAddress", "fieldAddress", needed=_taker_analogue, short=True
    ),
    # NOTE: The original bot only asked for the country if the participant wants to receive analogue gifts. But the
    #       country is also needed for analogue givers that do not allow international shipping, otherwise the
    #       assignment cannot respect it (see "Algorithmus reparieren" in the original docs/TODO.md).
    Question(
        State.INFORMATION_COUNTRY,
        "country",
        Kind.COUNTRY,
        "informationCountry",
        "fieldCountry",
        needed=lambda info: _taker_analogue(info) or _giver_analogue(info),
    ),
    Question(
        State.INFORMATION_STEAM_FRIENDSHIP_CODE,
        "steam_friendship_code",
        Kind.TEXT,
        "informationSteamFriendshipCode",
        "fieldSteamFriendshipCode",
        needed=_taker_digital,
        short=True,
        validate=is_valid_steam_friendship_code,
        invalid_text_key="invalidSteamFriendshipCode",
    ),
    Question(
        State.INFORMATION_DIGITAL_ADDRESS,
        "digital_address",
        Kind.TEXT,
        "informationDigitalAddress",
        "fieldDigitalAddress",
        needed=_taker_digital,
        short=True,
    ),
    Question(
        State.INFORMATION_INTERNATIONAL_ALLOWED,
        "international_allowed",
        Kind.BOOL,
        "informationInternationalAllowed",
        "fieldInternationalAllowed",
        needed=_giver_analogue,
    ),
    Question(State.INFORMATION_WISH_LIST, "wish_list", Kind.TEXT, "informationWishList", "fieldWishList"),
    Question(
        State.INFORMATION_ALLERGIES, "allergies", Kind.TEXT, "informationAllergies", "fieldAllergies", needed=_taker_analogue
    ),
    Question(State.INFORMATION_GIFT_EXCLUSION, "gift_exclusion", Kind.TEXT, "informationGiftExclusion", "fieldGiftExclusion"),
    Question(State.INFORMATION_USER_EXCLUSION, "user_exclusion", Kind.TEXT, "informationUserExclusion", "fieldUserExclusion"),
    Question(State.INFORMATION_FREE_TEXT, "free_text", Kind.TEXT, "informationFreeText", "fieldFreeText"),
)

QUESTIONS_BY_STATE: dict[State, Question] = {question.state: question for question in QUESTIONS}


def next_question(info: Information, after: State | None, only_missing: bool) -> Question | None:
    """The next question to ask after the given state (or the first one if ``after`` is None).

    With ``only_missing``, questions that already have an answer are skipped. This is used when a single
    answer is changed: e.g. switching to analogue gifts then only asks for the address if none is known yet.
    """
    start = 0
    if after is not None and after in QUESTIONS_BY_STATE:
        start = QUESTIONS.index(QUESTIONS_BY_STATE[after]) + 1

    for question in QUESTIONS[start:]:
        if not question.needed(info):
            continue
        if only_missing and getattr(info, question.field) is not None:
            continue
        return question

    return None


def missing_questions(info: Information) -> list[Question]:
    return [q for q in QUESTIONS if q.needed(info) and getattr(info, q.field) is None]
