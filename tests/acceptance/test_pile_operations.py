from __future__ import annotations

from dataclasses import replace

import pytest

from foursouls.cards.loot import LOOT_COIN
from foursouls.cards.monsters import _REGISTRY, FLY
from foursouls.cards.treasures import DRY_BABY
from foursouls.engine.events import PileObserved, RollCancelled
from foursouls.engine.printed_sequence import PrintedSequence, ResolutionChoice
from foursouls.engine.rng import RNG
from foursouls.model.abilities import (
    AbilityContext,
    AbilityDefinition,
    AbilitySource,
    ChosenPlayerSelector,
    ExpandSlotsEffect,
    MoveCardEffect,
    PileOperationEffect,
)
from foursouls.model.commands import (
    AttackMonster,
    ChooseTarget,
    DeclineDecision,
    PassPriority,
    RollCombat,
)
from foursouls.model.decisions import BindingStage
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.model.target import PileCardTarget
from foursouls.rulesets.common.setup import setup_game

A, B = PlayerId("A"), PlayerId("B")


def _game():
    return setup_game(
        GameState.from_players([PlayerState(A, 3, 3), PlayerState(B, 3, 3)]),
        loot_cards=[CardRef(InstanceId(f"loot-{i}"), LOOT_COIN) for i in range(4)],
        treasure_cards=[
            CardRef(InstanceId(f"treasure-{i}"), DRY_BABY) for i in range(2)
        ],
        monster_cards=[CardRef(InstanceId(f"monster-{i}"), FLY) for i in range(2)],
        starting_hand_size=0,
        shop_size=1,
        monster_slot_count=1,
        rng=RNG(17),
        check_conservation=True,
    )


def _pass(game):
    events = []
    for _ in (A, B):
        events.extend(game.step(PassPriority(), actor=game.acting_seat).events)
    return events


def _resolve(game, *effects, targets=()):
    source = game.zones.monster_slots.get(0)
    game.push_to_stack(
        controller_id=A,
        metadata=StackMetadata(StackKind.SYSTEM, StackSourceKind.RULES),
        effect=PrintedSequence(effects),
        context=AbilityContext(
            "pile-test",
            AbilitySource(source.card_ref, "monster_slot", source.zone_entry_id),
            A,
            selected_targets=targets,
        ),
    )
    _pass(game)


def _observed(game, viewer):
    return [
        event.cards
        for event in game.observe(viewer).events
        if isinstance(event, PileObserved)
    ]


def test_short_private_reorder_uses_exact_copies_and_rejects_stale_commands():
    game = _game()
    _pass(game)
    cards = game.zones.loot_deck.cards
    initial = cards.copy()
    _resolve(game, PileOperationEffect(operation="reorder", deck="loot", count=5))

    assert _observed(game, A) == [tuple(reversed(initial))]
    assert not _observed(game, B)
    assert not game.get_legal_actions(actor=B)
    assert not game.observe(B).actions
    choices = [action.command for action in game.get_legal_actions(actor=A)]
    assert len(choices) == 3
    assert all(isinstance(choice, ChooseTarget) for choice in choices)
    first = choices[-1]
    with pytest.raises(ValueError, match="authorized"):
        game.step(first, actor=B)
    game.step(first, actor=A)
    assert cards == initial
    with pytest.raises(ValueError, match="no longer pending"):
        game.step(first, actor=A)
    second = game.get_legal_actions(actor=A)[0].command
    game.step(second, actor=A)
    assert cards == [initial[1], initial[2], initial[0]]
    assert game.pending_decision is None
    game.assert_card_conservation()


def test_other_seat_cannot_distinguish_hidden_reorder_windows():
    definition = PileOperationEffect(operation="reorder", deck="loot", count=2)
    normal, reversed_order = _game(), _game()
    _pass(normal)
    _pass(reversed_order)
    reversed_order.zones.loot_deck.cards.reverse()
    for game in (normal, reversed_order):
        _resolve(game, definition)
    assert _observed(normal, A) != _observed(reversed_order, A)
    assert normal.observe(B) == reversed_order.observe(B)


def test_declined_earlier_choice_does_not_reveal_a_pile():
    game = _game()
    _pass(game)
    _resolve(
        game,
        ResolutionChoice(
            ChosenPlayerSelector(stage=BindingStage.RESOLUTION, optional=True)
        ),
        PileOperationEffect(operation="reveal", deck="loot", count=1),
    )
    decline = next(
        a.command
        for a in game.get_legal_actions(actor=A)
        if isinstance(a.command, DeclineDecision)
    )
    game.step(decline, actor=A)
    assert not _observed(game, A) and not _observed(game, B)


@pytest.mark.parametrize("operation", ["look", "reveal"])
def test_look_and_reveal_have_distinct_audiences(operation):
    game = _game()
    _pass(game)
    cards = game.zones.loot_deck.cards
    initial = cards.copy()
    _resolve(game, PileOperationEffect(operation=operation, deck="loot", count=2))
    top = [tuple(reversed(initial[-2:]))]
    assert _observed(game, A) == top
    assert _observed(game, B) == (top if operation == "reveal" else [])
    assert cards == initial


def test_private_search_can_retire_a_card_with_its_origin():
    game = _game()
    _pass(game)
    _resolve(
        game,
        PileOperationEffect(
            operation="search",
            deck="loot",
            card_ids=(LOOT_COIN,),
            destination="retired",
        ),
    )
    assert not game.observe(B).actions and not _observed(game, B)
    choice = game.get_legal_actions(actor=A)[-1].command
    assert isinstance(choice.target, PileCardTarget)
    selected = choice.target.card_ref
    game.step(choice, actor=A)
    assert game.zones.retired[selected.instance_id] == ("loot", selected)
    assert [card.ref for card in game.observe(B).retired] == [selected]
    assert selected not in game.zones.loot_deck.cards and not game.zones.holding
    game.assert_card_conservation()


def test_single_declarative_pile_effect_uses_the_normal_trigger_path(monkeypatch):
    ability = AbilityDefinition.model_validate(
        {
            "ability_id": "fixture_reorder",
            "kind": "triggered",
            "trigger": {"type": "event", "event_type": "MonsterEnteredActiveSlot"},
            "effects": [
                {
                    "type": "pile_operation",
                    "operation": "reorder",
                    "deck": "loot",
                    "count": 2,
                }
            ],
        }
    )
    monkeypatch.setitem(_REGISTRY, FLY, replace(_REGISTRY[FLY], abilities=(ability,)))
    game = _game()
    _pass(game)
    _pass(game)
    assert game.pending_decision is not None
    assert len(game.get_legal_actions(actor=A)) == 2
    assert not game.get_legal_actions(actor=B)
    command = game.get_legal_actions(actor=A)[1].command
    game.step(command, actor=A)
    game.assert_card_conservation()


def test_holding_can_only_move_a_live_card_to_its_matching_discard():
    game = _game()
    _pass(game)
    draw = game.zones.treasure_deck.peek()
    target = PileCardTarget("treasure", "deck", 0, draw)
    assert game.zones.take_into_holding(target, game.rng)
    assert not game.zones.take_into_holding(target, game.rng)
    assert not game.observe(B).retired
    game.assert_card_conservation()
    assert game.zones.move_held(draw.instance_id, "discard", game.rng)
    assert not game.zones.move_held(draw.instance_id, "discard", game.rng)
    assert game.zones.treasure_discard.cards == [draw]
    assert game.zones.loot_discard.empty() and game.zones.monster_discard.empty()
    game.assert_card_conservation()


@pytest.mark.parametrize("slots", ["shop", "monster"])
def test_expand_refills_a_new_slot_without_moving_the_existing_occupant(slots):
    game = _game()
    _pass(game)
    zone = game.zones.shop_slots if slots == "shop" else game.zones.monster_slots
    existing = zone.get(0)
    _resolve(game, ExpandSlotsEffect(slots=slots))
    assert len(zone) == 2
    assert zone.get(0) is existing
    assert zone.get(1) is not None
    game.assert_card_conservation()


def test_moving_a_monster_to_its_deck_retires_the_original_incarnation():
    game = _game()
    _pass(game)
    old = game.monster_target(0)
    _resolve(game, MoveCardEffect(destination="top"), targets=(old,))

    new = game.monster_target(0)
    assert new.card_ref == old.card_ref
    assert new.zone_entry_id != old.zone_entry_id
    assert game.zone_identities.resolve(old.zone_entry_id) is None
    assert game.zone_identities.resolve(new.zone_entry_id) == new
    game.assert_card_conservation()

    _resolve(game, MoveCardEffect(destination="retired"), targets=(old,))
    assert game.monster_target(0) == new
    assert not game.zones.retired
    game.assert_card_conservation()


def test_moving_the_defender_invalidates_its_pending_attack_roll():
    game = _game()
    _pass(game)
    old = game.monster_target(0)
    for command in (AttackMonster(0), RollCombat()):
        action = next(a for a in game.get_legal_actions() if a.command == command)
        game.step(action.command, actor=game.acting_seat)
    (roll,) = game.pending_rolls()
    _resolve(game, MoveCardEffect(destination="top"), targets=(old,))
    assert game.combat is None
    assert game.monster_target(0).zone_entry_id != old.zone_entry_id
    assert [
        event.stack_id for event in _pass(game) if isinstance(event, RollCancelled)
    ] == [roll.stack_id]
    game.assert_card_conservation()
