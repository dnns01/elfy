"""The assignment checked against an independent formulation of the rules, and against brute force."""

from __future__ import annotations

import itertools
import random

import pytest

from elfy.domain.assignment import AssignmentError, Participant, assign, score
from elfy.domain.enums import GiftType
from elfy.domain.verification import verify

A, D, ALL = GiftType.ANALOGUE, GiftType.DIGITAL, GiftType.ALL


def p(i: int, giver=ALL, taker=ALL, country: str | None = "de", international: bool = True) -> Participant:
    return Participant(i, f"p{i}", giver, taker, country, international)


def random_group(rng: random.Random, size: int) -> tuple[list[Participant], set, set]:
    participants = [
        p(
            i,
            rng.choice([A, D, ALL]),
            rng.choice([A, D, ALL]),
            rng.choice(["de", "at", "ch", None]) if rng.random() < 0.9 else "DE ",
            rng.random() < 0.4,
        )
        for i in range(size)
    ]
    ids = [x.id for x in participants]
    exclusions = {(g, t) for g in ids for t in ids if g != t and rng.random() < 0.1}
    past_pairs = {(g, t) for g in ids for t in ids if g != t and rng.random() < 0.15}
    return participants, exclusions, past_pairs


# ---------------------------------------------------------------------- the checker itself


def test_valid_assignment():
    people = [p(1), p(2), p(3)]
    result = verify(people, {1: 2, 2: 3, 3: 1})
    assert result.valid
    assert result.exact_gift_type == 3 and result.same_country == 3


@pytest.mark.parametrize(
    ("people", "pairs", "exclusions", "message"),
    [
        ([p(1), p(2), p(3)], {1: 2, 2: 3}, (), "p3 hat kein Wichtelkind"),
        ([p(1), p(2), p(3)], {1: 2, 2: 1, 3: 1}, (), "p1 wird mehrfach bewichtelt"),
        ([p(1), p(2), p(3)], {1: 1, 2: 3, 3: 2}, (), "p1 bewichtelt sich selbst"),
        ([p(1, giver=A), p(2, taker=D), p(3)], {1: 2, 2: 3, 3: 1}, (), "Bewichtelungsarten passen nicht"),
        (
            [p(1, giver=A, international=False), p(2, country="at"), p(3)],
            {1: 2, 2: 3, 3: 1},
            (),
            "kein Versand ins Ausland",
        ),
        (
            [p(1, international=False, country=None), p(2, taker=A), p(3)],
            {1: 2, 2: 3, 3: 1},
            (),
            "kein Versand ins Ausland",
        ),
        ([p(1), p(2), p(3)], {1: 2, 2: 3, 3: 1}, {(2, 3)}, "p2 hat p3 ausgeschlossen"),
        ([p(1), p(2), p(3), p(4)], {1: 2, 2: 1, 3: 4, 4: 3}, (), "direkter Tausch"),
    ],
)
def test_violations_are_found(people, pairs, exclusions, message):
    result = verify(people, pairs, exclusions)
    assert not result.valid
    assert any(message in violation for violation in result.violations), result.violations


def test_statistics():
    people = [
        p(1, giver=ALL, taker=ALL, country="de", international=False),
        p(2, giver=A, taker=ALL, country="at", international=True),
        p(3, giver=D, taker=A, country="de"),
    ]
    # 1 -> 2: both "all", different countries, no shipping: digital only.  2 -> 3: analogue abroad.  3 -> 1: digital.
    result = verify(people, {1: 2, 2: 3, 3: 1}, past_pairs={(3, 1)})
    assert result.valid, result.violations
    assert (result.digital_only, result.international, result.past_pairs) == (1, 1, 1)
    assert result.same_country == 1


# ---------------------------------------------------------------------- the solver against the checker


def brute_force(participants, exclusions, past_pairs) -> int | None:
    """The best score over all valid assignments, None if there is none."""
    ids = [x.id for x in participants]
    by_id = {x.id: x for x in participants}
    best = None
    for takers in itertools.permutations(ids):
        pairs = dict(zip(ids, takers, strict=True))
        if verify(participants, pairs, exclusions).valid:
            total = sum(score(by_id[g], by_id[t], past_pairs) for g, t in pairs.items())
            best = total if best is None else max(best, total)
    return best


@pytest.mark.parametrize("seed", range(150))
def test_small_groups_against_brute_force(seed):
    """Finds an assignment exactly when one exists, and it is valid and as good as the best possible one."""
    rng = random.Random(seed)
    participants, exclusions, past_pairs = random_group(rng, rng.randint(3, 7))
    best = brute_force(participants, exclusions, past_pairs)

    if best is None:
        with pytest.raises(AssignmentError):
            assign(participants, exclusions, past_pairs, rng=random.Random(seed), time_budget=0.2)
        return

    result = assign(participants, exclusions, past_pairs, rng=random.Random(seed), time_budget=0.2)
    assert verify(participants, result.pairs, exclusions, past_pairs).valid
    assert result.score == best


@pytest.mark.parametrize("seed", range(80))
def test_larger_groups_are_valid(seed):
    rng = random.Random(seed)
    participants, exclusions, past_pairs = random_group(rng, rng.randint(15, 60))
    try:
        result = assign(participants, exclusions, past_pairs, rng=random.Random(seed), time_budget=0.03)
    except AssignmentError:
        return  # Too strict groups are possible; the small groups show that "impossible" is reported correctly.
    verification = verify(participants, result.pairs, exclusions, past_pairs)
    assert verification.valid, verification.violations
