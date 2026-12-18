from dataclasses import FrozenInstanceError, replace

import pytest

from foursouls.engine.stack import Stack
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import (
    ActivationMode,
    StackKind,
    StackMetadata,
    StackSourceKind,
)


def test_stack_lifo():
    st = Stack()
    p1 = PlayerId("P1")

    a = st.push(
        controller_id=p1,
        metadata=StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES),
        effect="E1",
        label="first",
    )
    b = st.push(
        controller_id=p1,
        metadata=StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES),
        effect="E2",
        label="second",
    )

    assert len(st) == 2
    assert st.top() == b

    popped1 = st.pop()
    assert popped1 == b
    assert st.top() == a

    popped2 = st.pop()
    assert popped2 == a
    assert st.empty()


def test_stack_ids_increase():
    st = Stack()
    p1 = PlayerId("P1")

    a = st.push(
        controller_id=p1,
        metadata=StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES),
        effect=None,
    )
    b = st.push(
        controller_id=p1,
        metadata=StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES),
        effect=None,
    )

    assert a.stack_id == 1
    assert b.stack_id == 2


def test_pop_empty_raises():
    st = Stack()
    try:
        st.pop()
        assert False, "Expected IndexError"
    except IndexError:
        pass


def test_typed_matching_uses_metadata_and_preserves_stack_order():
    stack = Stack()
    player = PlayerId("P1")
    ref = CardRef(InstanceId("card-1"), CardId("misleading-display-name"))
    effect = object()
    loot = stack.push(
        controller_id=player,
        effect=effect,
        label="Ability",
        metadata=StackMetadata(StackKind.LOOT_PLAY, StackSourceKind.LOOT, ref),
    )
    item = stack.push(
        controller_id=player,
        effect=effect,
        label="Loot",
        metadata=StackMetadata(
            StackKind.ACTIVATED_ABILITY,
            StackSourceKind.ITEM,
            ref,
            ability_id="tap",
            activation_mode=ActivationMode.TAP,
        ),
    )
    character = stack.push(
        controller_id=player,
        effect=effect,
        label="Loot",
        metadata=replace(item.metadata, source_kind=StackSourceKind.CHARACTER),
    )
    renamed = stack.push(
        controller_id=player,
        effect=effect,
        label="Combat damage",
        metadata=item.metadata,
    )
    assert stack.matching(kind=StackKind.ACTIVATED_ABILITY) == (
        item,
        character,
        renamed,
    )
    assert stack.matching(source_kind=StackSourceKind.ITEM) == (item, renamed)
    assert stack.matching(kind=StackKind.LOOT_PLAY) == (loot,)
    assert stack.matching(kind=StackKind.DIE_ROLL) == ()
    assert stack.matching(kind=StackKind.DEATH) == ()
    assert loot.metadata.holds_physical_card and not item.metadata.holds_physical_card
    with pytest.raises(FrozenInstanceError):
        item.controller_id = PlayerId("P2")
    with pytest.raises(FrozenInstanceError):
        item.metadata.ability_id = "other"


@pytest.mark.parametrize(
    "kind, source_kind, kwargs",
    [
        ("loot_play", StackSourceKind.LOOT, {}),
        (StackKind.LOOT_PLAY, StackSourceKind.RULES, {}),
        (StackKind.TRIGGERED_ABILITY, StackSourceKind.RULES, {"ability_id": "trigger"}),
        (
            StackKind.DEATH,
            StackSourceKind.RULES,
            {"activation_mode": ActivationMode.PAID},
        ),
        (StackKind.SYSTEM, StackSourceKind.RULES, {"zone_entry_id": "phantom"}),
    ],
)
def test_invalid_stack_metadata_is_rejected(kind, source_kind, kwargs):
    with pytest.raises((TypeError, ValueError)):
        StackMetadata(kind, source_kind, **kwargs)


@pytest.mark.parametrize(
    ("zone", "expected"),
    [
        ("monster_slot", StackSourceKind.MONSTER),
        ("curse", StackSourceKind.MONSTER),
        ("item", StackSourceKind.ITEM),
        ("character", StackSourceKind.CHARACTER),
        ("loot", StackSourceKind.LOOT),
    ],
)
def test_ability_source_zone_maps_to_one_stack_source_kind(zone, expected):
    assert StackSourceKind.for_zone(zone) is expected


def test_unknown_ability_source_zone_is_rejected():
    with pytest.raises(ValueError):
        StackSourceKind.for_zone("discard")
