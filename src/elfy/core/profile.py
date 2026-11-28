"""The Wichtel profile ("Steckbrief")."""

from __future__ import annotations

from elfy.core.questionnaire import is_valid_steam_friendship_code
from elfy.core.replies import ProfileField
from elfy.db.models import Contact, Information
from elfy.domain.enums import GiftType
from elfy.texts import Texts


def gift_type_label(texts: Texts, gift_type: GiftType | None) -> str:
    match gift_type:
        case GiftType.ANALOGUE:
            return texts.giftTypeAnalogue
        case GiftType.DIGITAL:
            return texts.giftTypeDigital
        case GiftType.ALL:
            return texts.giftTypeAll
        case _:
            return texts.giftTypeNothing


def profile_fields(texts: Texts, contact: Contact, info: Information, full: bool) -> list[ProfileField]:
    """
    :param full: True for the participant's own overview (everything), False for the profile the gift giver gets.
    """

    def show(value: str | None) -> str:
        return value if value else texts.emptyValue

    fields = [
        ProfileField(texts.profileName, contact.display_name, compact=True),
        ProfileField(texts.profileGiftType, gift_type_label(texts, info.gift_type_as_taker), compact=True),
    ]

    taker_type = info.gift_type_as_taker
    send_analogue = taker_type is not None and taker_type.includes_analogue
    send_digital = taker_type is not None and taker_type.includes_digital

    if full:
        fields.append(ProfileField(texts.fieldGiftTypeAsGiver, gift_type_label(texts, info.gift_type_as_giver), compact=True))
        if info.gift_type_as_giver is not None and info.gift_type_as_giver.includes_analogue:
            fields.append(
                ProfileField(texts.fieldInternationalAllowed, texts.bool_value(info.international_allowed), compact=True)
            )

    if send_analogue or (full and info.country):
        fields.append(ProfileField(texts.profileCounty, show(info.country), compact=True))

    if send_analogue:
        fields.append(ProfileField(texts.profileAddress, show(info.address), compact=True))

    if send_digital:
        fields.append(ProfileField(texts.profileDigitalAddress, show(info.digital_address), compact=True))

        # The Steam friendship codes are distributed to all Wichtels at once, so the giver does not get it here.
        code = (info.steam_friendship_code or "").strip()
        if full and is_valid_steam_friendship_code(code):
            fields.append(ProfileField(texts.profileSteamFriendshipCode, code, compact=True))

    if full and info.user_exclusion:
        fields.append(ProfileField(texts.profileUserExclusion, info.user_exclusion, compact=True))

    fields.append(ProfileField(texts.profileWishlist, show(info.wish_list), compact=False))

    if send_analogue:
        fields.append(ProfileField(texts.profileAllergies, show(info.allergies), compact=False))

    fields.append(ProfileField(texts.profileExclusion, show(info.gift_exclusion), compact=False))
    fields.append(ProfileField(texts.profileFreeText, show(info.free_text), compact=False))

    return fields
