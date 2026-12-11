from dataclasses import replace

import pytest

from foursouls.cards.bonus_souls import (
    SOUL_OF_GLUTTONY,
    SOUL_OF_GREED,
    SOUL_OF_GUPPY,
)
from foursouls.engine.bonus_souls import (
    BonusSoulMetrics,
    BonusSoulZone,
    eligible_bonus_souls,
    plan_bonus_soul_claims,
)
from foursouls.engine.rng import RNG
from foursouls.model.refs import CardRef, InstanceId, PlayerId


def _zone():
    card_ids = (SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY)
    cards = [CardRef(InstanceId(str(i)), card_id) for i, card_id in enumerate(card_ids)]
    return BonusSoulZone.from_supply(cards, RNG(8))


@pytest.mark.parametrize(
    "metric,limit,card_id",
    [
        ("cents", 25, SOUL_OF_GREED),
        ("hand_size", 10, SOUL_OF_GLUTTONY),
        ("guppy_items", 2, SOUL_OF_GUPPY),
    ],
)
@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_exact_threshold(metric, limit, card_id, offset):
    zone = _zone()
    snapshot = replace(BonusSoulMetrics(0, 0, 0), **{metric: limit + offset})
    assert tuple(ref.card_id for ref in eligible_bonus_souls(zone, snapshot)) == (
        (card_id,) if offset >= 0 else ()
    )


def test_multiple_qualifying_souls_follow_active_order_without_mutation():
    zone = _zone()
    before = zone.active
    assert eligible_bonus_souls(zone, BonusSoulMetrics(30, 12, 3)) == before
    assert zone.active == before


def test_sequential_first_claim_wins_even_if_original_player_loses_resources():
    zone = _zone()
    first = eligible_bonus_souls(zone, BonusSoulMetrics(25, 0, 0))[0]
    assert zone.claim(first)
    assert eligible_bonus_souls(zone, BonusSoulMetrics(0, 0, 0)) == ()
    assert eligible_bonus_souls(zone, BonusSoulMetrics(100, 0, 0)) == ()
    assert zone.retire_claimed(first)
    assert eligible_bonus_souls(zone, BonusSoulMetrics(100, 0, 0)) == ()


def test_disabled_mode_has_no_claims_even_above_every_threshold():
    assert eligible_bonus_souls(BonusSoulZone(), BonusSoulMetrics(100, 20, 4)) == ()


def test_atomic_batch_grants_distinct_souls_without_order_bias():
    zone = _zone()
    p1, p2 = PlayerId("P1"), PlayerId("P2")
    snapshots = [(p1, BonusSoulMetrics(25, 0, 0)), (p2, BonusSoulMetrics(0, 10, 0))]
    plan = plan_bonus_soul_claims(zone, snapshots)
    assert {ref.card_id: seat for ref, seat in plan} == {
        SOUL_OF_GREED: p1,
        SOUL_OF_GLUTTONY: p2,
    }
    assert plan == plan_bonus_soul_claims(zone, list(reversed(snapshots)))
    assert len(zone.active) == 3


def test_contested_soul_fails_before_any_claim_mutation():
    zone = _zone()
    before = zone.active
    with pytest.raises(ValueError, match="requires a ruling"):
        plan_bonus_soul_claims(
            zone,
            [
                (PlayerId("P1"), BonusSoulMetrics(25, 10, 0)),
                (PlayerId("P2"), BonusSoulMetrics(25, 0, 0)),
            ],
        )
    assert zone.active == before
