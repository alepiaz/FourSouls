from dataclasses import replace

import pytest
from pydantic import ValidationError

from foursouls.cards.bonus_souls import (
    BONUS_SOUL_REGISTRY,
    SOUL_OF_GLUTTONY,
    SOUL_OF_GREED,
    SOUL_OF_GUPPY,
    BonusSoulDef,
    get_bonus_soul_def,
)
from foursouls.engine.bonus_souls import BonusSoulZone
from foursouls.engine.rng import RNG
from foursouls.model.refs import CardId, CardRef, InstanceId


def supply() -> list[CardRef]:
    return [
        CardRef(InstanceId(f"bonus-{i}"), card_id)
        for i, card_id in enumerate(
            (SOUL_OF_GREED, SOUL_OF_GLUTTONY, SOUL_OF_GUPPY)
        )
    ]


@pytest.mark.parametrize(
    ("card_id", "metric", "threshold"),
    [
        (SOUL_OF_GREED, "cents", 25),
        (SOUL_OF_GLUTTONY, "hand_size", 10),
        (SOUL_OF_GUPPY, "guppy_items", 2),
    ],
)
def test_printed_definition(card_id, metric, threshold):
    definition = get_bonus_soul_def(card_id)
    assert (definition.metric, definition.threshold, definition.soul_value) == (
        metric, threshold, 1
    )
    assert len(BONUS_SOUL_REGISTRY) == 3


def test_catalog_schema_rejects_nonpositive_threshold():
    with pytest.raises(ValidationError):
        BonusSoulDef(metric="cents", threshold=0, soul_value=1)


def test_disabled_bonus_souls_consume_no_rng():
    rng = RNG(42)
    zone = BonusSoulZone.from_supply([], rng)
    assert zone.active == zone.retired == ()
    assert rng.randint(0, 100000) == RNG(42).randint(0, 100000)


def test_setup_is_seeded_and_preserves_input_order_and_identity():
    cards = supply()
    original = list(cards)
    first = BonusSoulZone.from_supply(cards, RNG(42))
    second = BonusSoulZone.from_supply(cards, RNG(42))
    assert first.active == second.active
    assert set(first.active) == set(original)
    assert cards == original
    assert all(any(card is initial for initial in cards) for card in first.active)


@pytest.mark.parametrize("fault", ["short", "duplicate_ref", "duplicate_id", "unknown"])
def test_invalid_supply_rejected_without_rng_consumption(fault):
    cards = supply()
    if fault == "short":
        cards.pop()
    elif fault == "duplicate_ref":
        cards[1] = replace(cards[1], instance_id=cards[0].instance_id)
    elif fault == "duplicate_id":
        cards[1] = replace(cards[1], card_id=cards[0].card_id)
    else:
        cards[1] = replace(cards[1], card_id=CardId("FLY"))
    rng = RNG(7)
    with pytest.raises(ValueError):
        BonusSoulZone.from_supply(cards, rng)
    assert rng.randint(0, 100000) == RNG(7).randint(0, 100000)


def test_claim_and_retire_are_exact_and_once_only():
    zone = BonusSoulZone.from_supply(supply(), RNG(1))
    ref = zone.active[0]
    impostor = replace(ref, card_id=CardId("FLY"))
    assert not zone.claim(impostor)
    assert not zone.retire_claimed(ref)
    assert zone.claim(ref)
    assert not zone.claim(ref)
    assert ref not in zone.active
    assert not zone.retire_claimed(impostor)
    assert zone.retire_claimed(ref)
    assert zone.retired == (ref,)
    assert not zone.retire_claimed(ref)
    assert not zone.claim(ref)
