"""Independent check of an assignment against the rules of the Wichteln.

The rules are deliberately written down a second time here instead of reusing the solver's functions, so an
error in the solver cannot hide itself in the check. The rules (see also the README):

1. Every participant gives exactly one gift and receives exactly one gift; nobody gives to themselves.
2. The gift types fit: what the giver offers (analogue, digital or both) matches what the taker wants.
3. If the gift has to be analogue (one side chose only "analogue"), both live in the same country, unless the
   giver allows international shipping.
4. Nobody gets somebody they excluded (wish exclusions from the registration and manual exclusions).
5. No direct swap: if A gives to B, B does not give to A.

Besides the violations, the check counts things worth knowing that are allowed but not ideal.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field

from elfy.domain.assignment import Participant
from elfy.domain.enums import GiftType

_ANALOGUE, _DIGITAL, _ALL = GiftType.ANALOGUE, GiftType.DIGITAL, GiftType.ALL


@dataclass
class Verification:
    participants: int = 0
    violations: list[str] = field(default_factory=list)
    """Human readable descriptions of broken rules; empty if the assignment is valid."""
    exact_gift_type: int = 0
    """Pairs whose gift types are exactly the same (no "both" needed to make them fit)."""
    same_country: int = 0
    international: int = 0
    """Pairs with an analogue gift across a border (allowed because the giver ships internationally)."""
    digital_only: int = 0
    """Pairs that both chose "both" but can only do digital (different countries, no international shipping)."""
    past_pairs: int = 0
    """Pairs that already existed in an earlier event."""

    @property
    def valid(self) -> bool:
        return not self.violations


def _offers(gift_type: GiftType) -> set[GiftType]:
    return {_ANALOGUE, _DIGITAL} if gift_type is _ALL else {gift_type}


def _lives_in_same_country(a: Participant, b: Participant) -> bool:
    if not a.country or not b.country:
        return False
    return a.country.strip().casefold() == b.country.strip().casefold()


def verify(
    participants: Collection[Participant],
    pairs: Mapping[int, int],
    exclusions: Collection[tuple[int, int]] = (),
    past_pairs: Collection[tuple[int, int]] = (),
) -> Verification:
    """Check ``pairs`` (giver ID -> taker ID) against all rules."""
    by_id = {p.id: p for p in participants}
    result = Verification(participants=len(by_id))
    exclusion_set, past_set = set(exclusions), set(past_pairs)

    def name(person_id: int) -> str:
        person = by_id.get(person_id)
        return person.name if person else f"#{person_id}"

    # 1. Everybody gives once and receives once:
    for person_id in by_id:
        if person_id not in pairs:
            result.violations.append(f"{name(person_id)} hat kein Wichtelkind.")
    received: dict[int, list[int]] = {}
    for giver_id, taker_id in pairs.items():
        if giver_id not in by_id or taker_id not in by_id:
            result.violations.append(f"Unbekannte Person im Paar {name(giver_id)} → {name(taker_id)}.")
            continue
        received.setdefault(taker_id, []).append(giver_id)
    for person_id in by_id:
        givers = received.get(person_id, [])
        if not givers:
            result.violations.append(f"{name(person_id)} wird von niemandem bewichtelt.")
        elif len(givers) > 1:
            result.violations.append(f"{name(person_id)} wird mehrfach bewichtelt ({', '.join(map(name, givers))}).")

    for giver_id, taker_id in pairs.items():
        giver, taker = by_id.get(giver_id), by_id.get(taker_id)
        if giver is None or taker is None:
            continue
        pair = f"{giver.name} → {taker.name}"

        if giver_id == taker_id:
            result.violations.append(f"{giver.name} bewichtelt sich selbst.")
            continue

        # 2. A common way of gifting:
        possible = _offers(giver.gift_type_as_giver) & _offers(taker.gift_type_as_taker)
        if not possible:
            result.violations.append(f"{pair}: Bewichtelungsarten passen nicht zusammen.")
            continue

        # 3. Analogue only works across borders if the giver ships internationally:
        same_country = _lives_in_same_country(giver, taker)
        if not same_country and not giver.international_allowed:
            if _DIGITAL in possible:
                possible = {_DIGITAL}
            else:
                result.violations.append(f"{pair}: nur analog möglich, aber kein Versand ins Ausland.")
                continue

        # 4. Exclusions:
        if (giver_id, taker_id) in exclusion_set:
            result.violations.append(f"{pair}: {giver.name} hat {taker.name} ausgeschlossen.")

        # 5. Direct swaps:
        if pairs.get(taker_id) == giver_id and giver_id < taker_id:
            result.violations.append(f"{pair}: direkter Tausch (beide bewichteln sich gegenseitig).")

        # Statistics:
        if giver.gift_type_as_giver is taker.gift_type_as_taker:
            result.exact_gift_type += 1
        if same_country:
            result.same_country += 1
        elif _ANALOGUE in (giver.gift_type_as_giver, taker.gift_type_as_taker):  # Has to be analogue.
            result.international += 1
        if giver.gift_type_as_giver is _ALL and taker.gift_type_as_taker is _ALL and possible == {_DIGITAL}:
            result.digital_only += 1
        if (giver_id, taker_id) in past_set:
            result.past_pairs += 1

    return result
