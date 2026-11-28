"""Platform independent description of what the bot sends.

The core logic only produces ``Reply`` objects; the Discord layer renders them as messages,
embeds, buttons and select menus. This keeps the dialog logic testable without Discord.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from elfy.domain.enums import State

_PREFIX = "elfy"


class ButtonStyle(StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    SUCCESS = "success"
    DANGER = "danger"


@dataclass(frozen=True)
class ButtonSpec:
    label: str
    custom_id: str
    style: ButtonStyle = ButtonStyle.PRIMARY


@dataclass(frozen=True)
class SelectSpec:
    placeholder: str
    custom_id: str
    options: tuple[tuple[str, str], ...]
    """(label, value) pairs."""


@dataclass(frozen=True)
class ProfileField:
    headline: str
    text: str
    compact: bool
    """Compact fields are shown together (e.g. as embed fields), normal ones separately (e.g. one embed each)."""


@dataclass
class Reply:
    text: str = ""
    buttons: list[ButtonSpec] = field(default_factory=list)
    select: SelectSpec | None = None
    fields: list[ProfileField] = field(default_factory=list)
    mention_roles: bool = False
    """Allow role mentions in this message (only used for moderation notifications)."""


# --- Custom IDs ---
#
# Answer components: "elfy:a:<state>:<value>" – only valid while the participant is in <state>. Old buttons
#                    therefore cannot trigger anything once the conversation moved on.
# Menu components:   "elfy:m:<action key>"   – run an action (if it is available in the current state).
# All information is contained in the custom ID, so buttons keep working after a restart of the bot.


@dataclass(frozen=True)
class ComponentId:
    kind: str
    """'answer' or 'menu'."""
    state: State | None = None
    value: str = ""
    action: str = ""


def answer_id(state: State, value: str = "") -> str:
    return f"{_PREFIX}:a:{state.value}:{value}"


def menu_id(action: str) -> str:
    return f"{_PREFIX}:m:{action}"


def parse_component_id(custom_id: str) -> ComponentId | None:
    parts = custom_id.split(":", 3)
    if len(parts) < 3 or parts[0] != _PREFIX:
        return None

    if parts[1] == "m":
        return ComponentId(kind="menu", action=parts[2])

    if parts[1] == "a":
        try:
            state = State(parts[2])
        except ValueError:
            return None
        return ComponentId(kind="answer", state=state, value=parts[3] if len(parts) > 3 else "")

    return None
