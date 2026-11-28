"""All texts of the bot (messages, button labels, ...) from config/texts.json.

Texts contain tokens in the form ``{object.parameter}`` (e.g. ``{contact.nickname}`` or
``{var.currentEventName}``). The object part only documents where a value comes from; the
parameter name is used for the lookup. Missing values raise a KeyError, so a typo in a text
file is noticed immediately instead of silently sending broken messages.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

TOKEN_PATTERN = re.compile(r"\{(\w+)\.(\w+)\}")

_CONTACT_OBJECTS = frozenset({"contact", "information"})


def render(template: str, contact: Mapping[str, Any] | None = None, **values: Any) -> str:
    """Replace all tokens in the template with the given values.

    Tokens of the objects ``contact``/``information`` are taken from ``contact``, all others
    (``var``, ``date``, …) from the keyword arguments – so ``{contact.name}`` and e.g.
    ``{var.name}`` do not collide.
    """

    def replace(match: re.Match[str]) -> str:
        source = (contact or {}) if match.group(1) in _CONTACT_OBJECTS else values
        parameter = match.group(2)
        if parameter not in source:
            raise KeyError(f"There is no value given for the token {match.group(0)}.")
        return str(source[parameter])

    return TOKEN_PATTERN.sub(replace, template)


class Texts:
    """Access by attribute (``texts.becameMember``) or key (``texts["becameMember"]``)."""

    def __init__(self, data: dict[str, str]):
        self._data = data

    @classmethod
    def load(cls, path: Path) -> Texts:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def keys(self) -> set[str]:
        return set(self._data)

    def __getattr__(self, key: str) -> str:
        if key.startswith("_"):
            raise AttributeError(key)
        try:
            return self._data[key]
        except KeyError:
            raise AttributeError(f"Unknown text '{key}'.") from None

    def __getitem__(self, key: str) -> str:
        return self._data[key]

    def bool_value(self, value: bool | None) -> str:
        if value is None:
            return self.emptyValue
        return self.yes if value else self.no
