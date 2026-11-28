from enum import StrEnum


class GiftType(StrEnum):
    ANALOGUE = "analogue"
    DIGITAL = "digital"
    ALL = "all"

    @property
    def includes_analogue(self) -> bool:
        return self in (GiftType.ANALOGUE, GiftType.ALL)

    @property
    def includes_digital(self) -> bool:
        return self in (GiftType.DIGITAL, GiftType.ALL)


class State(StrEnum):
    """The conversation state of a participant in the current event."""

    # Registration:
    NEW = "new"
    REGISTRATION = "registration"
    # Questionnaire:
    INFORMATION_GIFT_TYPE_AS_GIVER = "informationGiftTypeAsGiver"
    INFORMATION_GIFT_TYPE_AS_TAKER = "informationGiftTypeAsTaker"
    INFORMATION_ADDRESS = "informationAddress"
    INFORMATION_COUNTRY = "informationCountry"
    INFORMATION_STEAM_FRIENDSHIP_CODE = "informationSteamFriendshipCode"
    INFORMATION_DIGITAL_ADDRESS = "informationDigitalAddress"
    INFORMATION_INTERNATIONAL_ALLOWED = "informationInternationalAllowed"
    INFORMATION_WISH_LIST = "informationWishList"
    INFORMATION_ALLERGIES = "informationAllergies"
    INFORMATION_GIFT_EXCLUSION = "informationGiftExclusion"
    INFORMATION_USER_EXCLUSION = "informationUserExclusion"
    INFORMATION_FREE_TEXT = "informationFreeText"
    # Registered:
    WAITING = "waiting"
    CHANGE_SELECTION = "changeSelection"
    CONFIRM_DEREGISTRATION = "confirmDeregistration"
    # Registration has been closed, the assignment is pending or done, but profiles have not been distributed yet:
    ASSIGNMENT = "assignment"
    # Wichteln:
    WICHTELING = "wichteling"
    MESSAGE_TO_GIFT_GIVER = "messageToGiftGiver"
    MESSAGE_TO_GIFT_TAKER = "messageToGiftTaker"


class ExclusionReason(StrEnum):
    WISH = "wish"
    """Derived from the user exclusion answer of the giver; recreated each time the registration is closed."""
    MANUAL = "manual"
    """Entered by the moderation; never overwritten automatically."""
