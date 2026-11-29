"""The Wichtel assignment ("Auslosung").

Hard rules (a pair giver -> taker is only possible if all hold):

* nobody gets themselves,
* the gift types fit (giver's type equals taker's type, or one of them is "all"),
* if the giver does not allow international shipping and the gift must be analogue
  (giver or taker chose "analogue"), both live in the same country,
* the giver has not excluded the taker (wish/manual exclusions),
* no direct swap (A -> B and B -> A at the same time).

Soft rules (score, higher is better):

* +4 if the gift types match exactly,
* +2 if both live in the same country,
* -3 if both chose "all" but live in different countries without international shipping
  (only the digital way is left),
* -8 if the giver already had this taker in a previous event.

The solver finds valid assignments with a randomised backtracking search (most constrained giver first)
and improves each one with a local search that swaps the takers of two givers. The best result of several
randomised attempts within a time budget wins. The randomness ensures the result cannot be predicted.
"""

from __future__ import annotations

import random
import time
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field

from elfy.domain.enums import GiftType

SCORE_EXACT_GIFT_TYPE = 4
SCORE_SAME_COUNTRY = 2
SCORE_DIGITAL_ONLY_FALLBACK = -3
SCORE_PAST_PAIR = -8


@dataclass(frozen=True)
class Participant:
    id: int
    name: str
    gift_type_as_giver: GiftType
    gift_type_as_taker: GiftType
    country: str | None
    international_allowed: bool


@dataclass(frozen=True)
class AssignmentResult:
    pairs: dict[int, int]
    """giver ID -> taker ID"""
    score: int


@dataclass
class AssignmentError(Exception):
    reason: str
    """'not_enough_participants', 'no_candidates' or 'no_solution'."""
    participants: list[Participant] = field(default_factory=list)
    """For 'no_candidates': the participants that cannot give to or receive from anyone."""

    def __str__(self) -> str:
        return self.reason


def _same_country(giver: Participant, taker: Participant) -> bool:
    if not giver.country or not taker.country:
        return False
    return giver.country.strip().casefold() == taker.country.strip().casefold()


def is_compatible(giver: Participant, taker: Participant, exclusions: Collection[tuple[int, int]] = ()) -> bool:
    if giver.id == taker.id:
        return False

    if not (
        giver.gift_type_as_giver == GiftType.ALL
        or taker.gift_type_as_taker == GiftType.ALL
        or giver.gift_type_as_giver == taker.gift_type_as_taker
    ):
        return False

    analogue_forced = GiftType.ANALOGUE in (giver.gift_type_as_giver, taker.gift_type_as_taker)
    if analogue_forced and not giver.international_allowed and not _same_country(giver, taker):
        return False

    return (giver.id, taker.id) not in exclusions


def score(giver: Participant, taker: Participant, past_pairs: Collection[tuple[int, int]] = ()) -> int:
    result = 0

    if giver.gift_type_as_giver == taker.gift_type_as_taker:
        result += SCORE_EXACT_GIFT_TYPE

    if _same_country(giver, taker):
        result += SCORE_SAME_COUNTRY
    elif (
        not giver.international_allowed and giver.gift_type_as_giver == GiftType.ALL and taker.gift_type_as_taker == GiftType.ALL
    ):
        result += SCORE_DIGITAL_ONLY_FALLBACK

    if (giver.id, taker.id) in past_pairs:
        result += SCORE_PAST_PAIR

    return result


class _Solver:
    def __init__(
        self,
        participants: list[Participant],
        exclusions: set[tuple[int, int]],
        past_pairs: set[tuple[int, int]],
        rng: random.Random,
        node_budget: int,
    ):
        self.ids = [p.id for p in participants]
        self.rng = rng
        self.node_budget = node_budget
        self.candidates: dict[int, set[int]] = {}
        self.scores: dict[int, dict[int, int]] = {}

        for giver in participants:
            self.candidates[giver.id] = set()
            self.scores[giver.id] = {}
            for taker in participants:
                if is_compatible(giver, taker, exclusions):
                    self.candidates[giver.id].add(taker.id)
                    self.scores[giver.id][taker.id] = score(giver, taker, past_pairs)

    def total(self, pairs: dict[int, int]) -> int:
        return sum(self.scores[g][t] for g, t in pairs.items())

    def search(self) -> dict[int, int] | None:
        pairs: dict[int, int] = {}
        """giver -> taker"""
        giver_of: dict[int, int] = {}
        """taker -> giver"""
        nodes = 0

        def options(giver: int) -> set[int]:
            result = self.candidates[giver] - giver_of.keys()
            # Prevent direct swaps: whoever gives to this giver must not become its taker.
            swap_partner = giver_of.get(giver)
            if swap_partner is not None:
                result.discard(swap_partner)
            return result

        def step() -> bool:
            nonlocal nodes
            if len(pairs) == len(self.ids):
                return True

            nodes += 1
            if nodes > self.node_budget:
                return False

            # Most constrained unassigned giver first (random tie break):
            best_giver: int | None = None
            best_options: set[int] = set()
            best_key: tuple[int, float] | None = None
            for giver in self.ids:
                if giver in pairs:
                    continue
                giver_options = options(giver)
                key = (len(giver_options), self.rng.random())
                if best_key is None or key < best_key:
                    best_giver, best_options, best_key = giver, giver_options, key
                    if not giver_options:
                        return False

            assert best_giver is not None
            ordered = sorted(best_options, key=lambda t: self.scores[best_giver][t] + self.rng.random() * 3, reverse=True)

            for taker in ordered:
                pairs[best_giver] = taker
                giver_of[taker] = best_giver
                if step():
                    return True
                del pairs[best_giver]
                del giver_of[taker]
                if nodes > self.node_budget:
                    return False

            return False

        return dict(pairs) if step() else None

    def improve(self, pairs: dict[int, int]) -> None:
        """Local search: swap the takers of two givers while it increases the total score."""
        givers = list(pairs)
        improved = True
        while improved:
            improved = False
            self.rng.shuffle(givers)
            for i, a in enumerate(givers):
                for b in givers[i + 1 :]:
                    ta, tb = pairs[a], pairs[b]
                    if tb not in self.candidates[a] or ta not in self.candidates[b]:
                        continue
                    gain = self.scores[a][tb] + self.scores[b][ta] - self.scores[a][ta] - self.scores[b][tb]
                    if gain <= 0:
                        continue
                    pairs[a], pairs[b] = tb, ta
                    if pairs[pairs[a]] == a or pairs[pairs[b]] == b:
                        pairs[a], pairs[b] = ta, tb  # Would create a direct swap, revert.
                        continue
                    improved = True


def assign(
    participants: Iterable[Participant],
    exclusions: Iterable[tuple[int, int]] = (),
    past_pairs: Iterable[tuple[int, int]] = (),
    *,
    rng: random.Random | None = None,
    time_budget: float = 2.0,
    max_attempts: int = 100,
    node_budget: int = 50_000,
) -> AssignmentResult:
    """Run the assignment. Raises AssignmentError if there is no valid solution."""
    participant_list = list(participants)
    by_id = {p.id: p for p in participant_list}

    if len(participant_list) < 3:
        raise AssignmentError("not_enough_participants", participant_list)

    solver = _Solver(participant_list, set(exclusions), set(past_pairs), rng or random.Random(), node_budget)

    has_giver = {taker for takers in solver.candidates.values() for taker in takers}
    stuck = [p for p in participant_list if not solver.candidates[p.id] or p.id not in has_giver]
    if stuck:
        raise AssignmentError("no_candidates", stuck)

    best: AssignmentResult | None = None
    deadline = time.monotonic() + time_budget

    for attempt in range(max_attempts):
        if attempt > 0 and time.monotonic() > deadline:
            break

        pairs = solver.search()
        if pairs is None:
            continue

        solver.improve(pairs)
        total = solver.total(pairs)

        if best is None or total > best.score:
            best = AssignmentResult(pairs=pairs, score=total)

    if best is None:
        raise AssignmentError("no_solution")

    assert set(best.pairs) == set(by_id) and set(best.pairs.values()) == set(by_id)
    return best
