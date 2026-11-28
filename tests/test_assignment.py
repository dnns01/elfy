from __future__ import annotations

import random
import time

import pytest

from elfy.domain.assignment import AssignmentError, Participant, assign, is_compatible, score
from elfy.domain.enums import GiftType

A, D, ALL = GiftType.ANALOGUE, GiftType.DIGITAL, GiftType.ALL


def p(i: int, giver: GiftType = ALL, taker: GiftType = ALL, country: str | None = "de", international: bool = True):
    return Participant(i, f"p{i}", giver, taker, country, international)


def check_valid(participants, result, exclusions=()):
    by_id = {x.id: x for x in participants}
    assert sorted(result.pairs) == sorted(by_id)
    assert sorted(result.pairs.values()) == sorted(by_id)
    for giver, taker in result.pairs.items():
        assert is_compatible(by_id[giver], by_id[taker], set(exclusions))
        assert result.pairs[taker] != giver, "direct swap"


def test_compatibility_rules():
    assert not is_compatible(p(1), p(1))
    assert not is_compatible(p(1, giver=A), p(2, taker=D))
    assert is_compatible(p(1, giver=A), p(2, taker=ALL))
    assert is_compatible(p(1, giver=ALL), p(2, taker=D))
    # Analogue without international shipping needs the same country:
    assert not is_compatible(p(1, giver=A, international=False), p(2, taker=ALL, country="at"))
    assert not is_compatible(p(1, giver=ALL, international=False), p(2, taker=A, country="at"))
    assert not is_compatible(p(1, giver=A, international=False, country=None), p(2, taker=A))
    assert is_compatible(p(1, giver=A, international=True), p(2, taker=A, country="at"))
    # Both "all": digital is still possible.
    assert is_compatible(p(1, giver=ALL, international=False), p(2, taker=ALL, country="at"))
    assert not is_compatible(p(1), p(2), {(1, 2)})


def test_scores():
    assert score(p(1, giver=A), p(2, taker=A)) == 4 + 2
    assert score(p(1, giver=ALL, international=False), p(2, taker=ALL, country="at")) == 4 - 3
    assert score(p(1), p(2), {(1, 2)}) == 4 + 2 - 8


@pytest.mark.parametrize("seed", range(20))
def test_random_groups_are_valid(seed):
    rng = random.Random(seed)
    types = [A, D, ALL]
    participants = [p(i, rng.choice(types), rng.choice(types), rng.choice(["de", "at"]), rng.random() < 0.5) for i in range(12)]
    try:
        result = assign(participants, rng=random.Random(seed), time_budget=0.2)
    except AssignmentError:
        return  # Some random groups are impossible; validity is what matters here.
    check_valid(participants, result)


def test_minimum_three_participants():
    with pytest.raises(AssignmentError) as error:
        assign([p(1), p(2)])
    assert error.value.reason == "not_enough_participants"

    result = assign([p(1), p(2), p(3)], rng=random.Random(0))
    check_valid([p(1), p(2), p(3)], result)


def test_no_candidates_are_reported():
    participants = [p(1), p(2), p(3), p(4, giver=A, taker=A, international=False, country="ch")]
    with pytest.raises(AssignmentError) as error:
        assign(participants)
    assert error.value.reason == "no_candidates"
    assert [x.id for x in error.value.participants] == [4]


def test_exclusions_are_respected():
    participants = [p(i) for i in range(5)]
    exclusions = {(0, 1), (0, 2), (0, 3)}
    for seed in range(10):
        result = assign(participants, exclusions, rng=random.Random(seed), time_budget=0.1)
        check_valid(participants, result, exclusions)
        assert result.pairs[0] == 4


def test_past_pairs_are_avoided_when_possible():
    participants = [p(i) for i in range(6)]
    past = {(i, (i + 1) % 6) for i in range(6)}
    for seed in range(10):
        result = assign(participants, past_pairs=past, rng=random.Random(seed), time_budget=0.1)
        check_valid(participants, result)
        assert not set(result.pairs.items()) & past


def test_prefers_exact_gift_type_matches():
    participants = [p(0, A, A), p(1, A, A), p(2, A, A), p(3, D, D), p(4, D, D), p(5, D, D), p(6, ALL, ALL)]
    result = assign(participants, rng=random.Random(3))
    check_valid(participants, result)
    exact = sum(1 for g, t in result.pairs.items() if participants[g].gift_type_as_giver == participants[t].gift_type_as_taker)
    assert exact >= 5


def test_assignment_is_not_deterministic():
    participants = [p(i) for i in range(10)]
    results = {tuple(sorted(assign(participants, rng=random.Random(seed), time_budget=0.05).pairs.items())) for seed in range(10)}
    assert len(results) > 1


def test_impossible_due_to_swaps():
    # 0 and 1 can only give to each other (plus 2 can only receive from them) -> no solution without a swap.
    participants = [
        p(0, giver=A, taker=A, international=False, country="x"),
        p(1, giver=A, taker=A, international=False, country="x"),
        p(2, giver=D, taker=D),
    ]
    with pytest.raises(AssignmentError):
        assign(participants, time_budget=0.1)


def test_large_group_is_fast():
    rng = random.Random(42)
    participants = [
        p(i, rng.choice([A, D, ALL]), rng.choice([A, D, ALL]), rng.choice(["de", "at", "ch"]), rng.random() < 0.7)
        for i in range(250)
    ]
    start = time.monotonic()
    result = assign(participants, rng=random.Random(1), time_budget=1.0)
    assert time.monotonic() - start < 10
    check_valid(participants, result)
