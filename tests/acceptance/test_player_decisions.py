"""R23.1 public decision and immutable context acceptance."""
from dataclasses import FrozenInstanceError, asdict

import pytest

from foursouls.cards.loot import BUTTER_BEAN, LOOT_COIN
from foursouls.cards.monsters import CURSED_PSY_HORF, FLY
from foursouls.cards.treasures import MAMA_MEGA
from foursouls.engine.events import (
    CharacterActivated, DecisionCompleted, EffectFizzled, ItemActivated,
    StackItemCancelled, StackItemResolved,
)
from foursouls.engine.continuation import (
    ChildResult, Complete, ContinuationError, ExecutionStatus, WaitForChild, WaitForDecision,
)
from foursouls.engine.rng import RNG
from foursouls.rulesets.common.setup import setup_game
from foursouls.engine.target_resolver import TargetResolutionError, TargetResolver
from foursouls.model.abilities import AbilityDefinition, AbilityInstance, ChosenPlayerSelector, ChosenSoulSelector
from foursouls.model.commands import ActivateCharacterAbility, ActivateItem, ChooseTarget, DeclineDecision, PassPriority, PlayLoot
from foursouls.model.decisions import BindingStage, DecisionOutcome
from foursouls.model.effects import AppendMarkerEffect
from foursouls.model.stack_metadata import ActivationMode, StackKind, StackMetadata, StackSourceKind
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.target import ItemTarget, PlayerTarget, SoulTarget, StackItemTarget
from foursouls.rulesets.common.combat import place_monster_card, unregister_monster_abilities
from foursouls.rulesets.common.effects import CancelStackItemEffect

A, B, C = map(PlayerId, ("A", "B", "C"))


def _ref(name, card_id):
    return CardRef(InstanceId(name), card_id)


def _round(game):
    events = []
    for _ in game.state.turn_order:
        events.extend(game.step(PassPriority(), actor=game.priority.current()).events)
    return events


def _setup(monster_id=FLY, *, bonus_loot=None):
    from foursouls.cards.characters import ISAAC
    a, b, c = (PlayerState(player_id=seat, hp=5, max_hp=5) for seat in (A, B, C))
    if bonus_loot is not None:
        a.hand.append(bonus_loot)
    mama = _ref("mama", MAMA_MEGA)
    b.items.append(ItemInPlay(mama))
    b.character = ItemInPlay(_ref("isaac", ISAAC), eternal=True)
    source, other = _ref("source", monster_id), _ref("other", FLY)
    game = setup_game(
        GameState.from_players([a, b, c]),
        loot_cards=[_ref(f"loot-{i}", LOOT_COIN) for i in range(10)],
        treasure_cards=[], monster_cards=[source, other],
        rng=RNG(seed=4), check_conservation=True,
    )
    _round(game)
    slot = next(i for i in game.zones.monster_slots.filled_indices()
                if game.zones.monster_slots.get(i).card_ref == source)
    return game, mama, slot


def _install(game, slot, *, selectors, effect, following=()):
    """Attach a test-only definition to the existing physical monster."""
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = (AbilityDefinition.model_validate({
        "ability_id": "decision_fixture",
        "kind": "triggered",
        "trigger": {"type": "event", "event_type": "ItemActivated"},
        "targets": selectors,
        "effects": [effect, *following],
    }),)
    game.sync_monster_abilities()
    return game.event_dispatcher.subscriptions_for(ItemActivated)[0].ability


def test_printed_trigger_finishes_both_instructions_after_one_pass_cycle():
    game, mama, slot = _setup()
    _install(game, slot, selectors=[{"type": "triggering_player"}],
             effect={"type": "deal_damage", "amount": 2},
             following=({"type": "heal", "amount": 1},))
    _activate_off_turn(game, mama)
    item, trigger = game.stack.items()
    assert trigger.context.controller_id == A
    assert trigger.metadata.ability_id == "decision_fixture"
    game.state.get_player(B).hp = 5
    events = _round(game)
    assert game.state.get_player(B).hp == 4
    assert game.stack.items() == (item,)
    assert [event.stack_id for event in events if isinstance(event, StackItemResolved)] == [
        trigger.stack_id,
    ]
    game.assert_card_conservation()


def test_cancelled_printed_trigger_suppresses_all_instructions():
    game, mama, slot = _setup()
    ability = _install(game, slot, selectors=[{"type": "triggering_player"}],
                       effect={"type": "deal_damage", "amount": 2},
                       following=({"type": "grant_deck_attack"},))
    _activate_off_turn(game, mama)
    activation, trigger = game.stack.items()
    cancel = CancelStackItemEffect(trigger.stack_id, game.stack, game.log)
    game.push_to_stack(
        controller_id=A, metadata=StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES),
        effect=cancel,
    )
    events = _round(game)
    assert [event.stack_id for event in events if isinstance(event, StackItemCancelled)] == [
        trigger.stack_id,
    ]
    assert game.stack.items() == (activation,)
    assert not cancel.validate(game.state)
    assert game.state.get_player(B).hp == 5
    assert game.state.turn_flags.optional_deck_attacks == 0
    assert game.state.get_player(B).items[0].is_tapped and ability.uses == 1
    assert not game.zones.loot_discard.cards
    game.assert_card_conservation()


def test_two_occurrences_of_same_printed_ability_have_distinct_stack_ids():
    game, mama, slot = _setup()
    ability = _install(game, slot, selectors=[{"type": "triggering_player"}],
                       effect={"type": "deal_damage", "amount": 2},
                       following=({"type": "heal", "amount": 1},))
    _activate_off_turn(game, mama)
    game.emit(ItemActivated(C, "fixture:second-occurrence"))
    assert game.activate_next_trigger()
    _, first, second = game.stack.items()
    assert first.stack_id != second.stack_id
    assert first.metadata == second.metadata
    assert first.context.selected_targets == (PlayerTarget(B),)
    assert second.context.selected_targets == (PlayerTarget(C),)
    assert ability.uses == 2
    _round(game)
    assert game.state.get_player(B).hp == 5 and game.state.get_player(C).hp == 4
    _round(game)
    assert game.state.get_player(B).hp == 4 and game.state.get_player(C).hp == 4
    game.assert_card_conservation()


def test_invalid_pre_stack_target_fizzles_before_first_instruction():
    game, mama, slot = _setup()
    _install(game, slot, selectors=[{"type": "chosen_monster"}],
             effect={"type": "grant_deck_attack"},
             following=({"type": "force_attack"},))
    _activate_off_turn(game, mama)
    decision = game.pending_decision
    target = next(candidate for candidate in decision.candidates if candidate.slot_index != slot)
    game.step(ChooseTarget(decision.decision_id, target), actor=A)
    trigger = game.stack.top()
    removed = game.zones.monster_slots.get(target.slot_index)
    unregister_monster_abilities(game, removed)
    game.zones.monster_slots.remove_top(target.slot_index)
    place_monster_card(game, target.slot_index, removed.card_ref)
    assert game.monster_target(target.slot_index).zone_entry_id != target.zone_entry_id

    events = _round(game)
    assert [event.stack_id for event in events if isinstance(event, EffectFizzled)] == [
        trigger.stack_id,
    ]
    assert game.state.turn_flags.optional_deck_attacks == 0
    game.assert_card_conservation()


def test_activated_item_keeps_controller_but_skips_dependent_effect_after_transfer():
    game, mama, _ = _setup()
    _activate_off_turn(game, mama)
    entry, = game.stack.items()
    assert entry.metadata.kind is StackKind.ACTIVATED_ABILITY
    assert entry.metadata.source_kind is StackSourceKind.ITEM
    assert entry.metadata.activation_mode is ActivationMode.TAP
    original = entry.context
    inventory = game.state.get_player(B).items
    item = next(item for item in inventory if item.card_ref == mama)
    inventory.remove(item)
    assert item.card_ref == mama and item.is_tapped
    game.retire_play_card(mama, "item")
    game.state.get_player(A).items.append(item)
    new_target = game.register_play_card("item", ItemTarget(A, mama))
    assert new_target.zone_entry_id != original.source.zone_entry_id
    assert entry.controller_id == original.controller_id == B

    events = _round(game)
    assert any(isinstance(event, StackItemResolved) and event.stack_id == entry.stack_id
               for event in events)
    assert game.state.get_player(A).hp == game.state.get_player(B).hp == 5
    assert item in game.state.get_player(A).items and item.is_tapped
    game.assert_card_conservation()


def test_yaml_one_use_item_resolves_as_one_activation():
    game, mama, _ = _setup()
    _activate_off_turn(game, mama)
    entry, = game.stack.items()
    assert tuple(effect.type for effect in entry.effect.definitions) == ("destroy_source", "tap_effect")
    events = _round(game)
    assert [event.stack_id for event in events if isinstance(event, StackItemResolved)] == [
        entry.stack_id,
    ]
    assert game.state.get_player(A).hp == game.state.get_player(B).hp == 2
    assert game.zones.treasure_discard.cards.count(mama) == 1
    game.assert_card_conservation()


def test_butter_bean_cancels_entire_one_use_activation_without_refund():
    bean = _ref("bean", BUTTER_BEAN)
    game, mama, _ = _setup(bonus_loot=bean)
    _activate_off_turn(game, mama)
    activation, = game.stack.items()
    cancel = PlayLoot(bean, StackItemTarget(activation.stack_id))
    assert cancel in [action.command for action in game.get_legal_actions(actor=A)]
    game.step(cancel, actor=A)
    events = _round(game)
    assert [event.stack_id for event in events if isinstance(event, StackItemCancelled)] == [
        activation.stack_id,
    ]
    assert game.stack.empty()
    assert game.state.get_player(B).hp == 5
    assert any(item.card_ref == mama and item.is_tapped for item in game.state.get_player(B).items)
    assert not game.zones.treasure_discard.cards
    assert game.zones.loot_discard.cards.count(bean) == 1
    assert game.state.turn_flags.loot_plays_used == 1
    game.assert_card_conservation()


def test_sequence_adapter_returns_waits_and_resumes_the_same_instruction():
    game, mama, slot = _setup()
    _install(game, slot, selectors=[{"type": "triggering_player"}],
             effect={"type": "deal_damage", "amount": 2},
             following=({"type": "heal", "amount": 1}, {"type": "grant_deck_attack"}))
    _activate_off_turn(game, mama)
    item = game.stack.pop()
    sequence = item.effect
    execution = sequence.start(item, game)
    entry = item.stack_id
    child = game.stack.push(
        controller_id=A, effect=AppendMarkerEffect("unused"),
        metadata=StackMetadata(StackKind.DIE_ROLL, StackSourceKind.RULES),
    )
    assert not game.stack.can_cancel(child.stack_id)
    assert game.stack.pop() == child
    calls = []

    def run(frame, key, response):
        assert len(calls) < 5
        calls.append(key)
        if key == "deal_damage":
            with pytest.raises(ContinuationError, match="reentrant"):
                sequence.advance(execution, entry, game, run=run)
            return Complete("first")
        if key == "heal" and response is None:
            return WaitForDecision(game.ability_engine.resolution_decision(
                ChosenPlayerSelector(stage=BindingStage.RESOLUTION), frame.context, game,
                stack_id=entry,
            ))
        if key == "heal" and not isinstance(response, ChildResult):
            return WaitForChild(child.stack_id, opens_priority=False)
        if key == "heal":
            assert response.outcome == Complete(4)
            return Complete(4)
        assert frame.completed == (Complete("first"), Complete(4))
        # A rules adapter can finish a conditional instruction as a no-op.
        return Complete()

    waiting = sequence.advance(execution, entry, game, run=run)
    assert waiting.status is ExecutionStatus.WAITING_DECISION and waiting.cursor == 1
    decision = waiting.waiting.decision
    result = game.ability_engine.validate_decision_response(
        decision, ChooseTarget(decision.decision_id, PlayerTarget(B)), A, game,
    )
    execution.receive_decision(entry, result)
    assert sequence.advance(execution, entry, game, run=run).status is ExecutionStatus.WAITING_CHILD
    child_frame = execution.start_child(entry, child, ("scripted-roll",), game.priority.snapshot())
    assert child_frame.parent_stack_id == entry
    execution.advance(child.stack_id, lambda *_: Complete(4))
    execution.receive_child(entry, child.stack_id)
    with pytest.raises(ContinuationError):
        execution.receive_child(entry, child.stack_id)
    done = sequence.advance(execution, entry, game, run=run)
    assert done.status is ExecutionStatus.COMPLETED
    assert calls == ["deal_damage", "heal", "heal", "heal", "grant_deck_attack"]


def _activate_off_turn(game, mama):
    game.step(PassPriority(), actor=A)
    game.step(ActivateItem(mama.instance_id), actor=B)


def _snapshot(game):
    pending = game.ability_engine.trigger_queue.peek()
    return (
        game.pending_decision, pending.next_selector_index if pending else None,
        pending.ability.uses if pending else None, game.ability_engine._next_decision_id,
        tuple(game.log.events), game.rng._r.getstate(), game.stack.items(),
        game.priority.current(), frozenset(game.priority.passed),
        asdict(game.state),
    )


def test_item_activation_opens_authorized_public_choice_then_resolves():
    game, mama, slot = _setup()
    ability = _install(game, slot, selectors=[{"type": "chosen_player"}],
                       effect={"type": "deal_damage", "amount": 1})
    _activate_off_turn(game, mama)
    decision = game.pending_decision
    assert decision.decision_id == 1
    assert decision.stage is BindingStage.PRE_STACK
    assert decision.owner_id == A
    assert decision.candidates == tuple(map(PlayerTarget, (A, B, C)))
    assert decision.context.active_player_id == A
    assert decision.context.priority_holder_id == B
    assert decision.context.triggering_player_id == B
    assert decision.context.controller_id == A
    assert decision.context.source_controller_id is None
    assert game.stack.top().context.payer_id == B
    with pytest.raises(FrozenInstanceError):
        decision.context.controller_id = C
    with pytest.raises(FrozenInstanceError):
        decision.candidates += (PlayerTarget(A),)

    response = ChooseTarget(decision.decision_id, PlayerTarget(C))
    assert game.legal_commands(actor=B) == []
    assert game.get_legal_actions(actor=B) == []
    assert {a.command for a in game.get_legal_actions(actor=A)} == {
        ChooseTarget(1, target) for target in decision.candidates
    }
    assert all(a.decision is decision for a in game.get_legal_actions(actor=A))

    before = _snapshot(game)
    for command, actor in (
        (response, B), (response, None), (ChooseTarget(999, response.target), A),
        (ChooseTarget(1, PlayerTarget(PlayerId("unknown"))), A),
        (DeclineDecision(1), A), (PassPriority(), A),
    ):
        with pytest.raises(ValueError):
            game.step(command, actor=actor)
        assert _snapshot(game) == before

    # The original ability stays queued even after bookkeeping and source changes.
    ability.controller_id = C
    original_source = decision.context.source
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    game.zones.monster_slots.remove_top(slot)
    game.zones.monster_discard.add(monster.card_ref)
    game.step(response, actor=A)
    assert game.pending_decision is None
    entry = game.stack.top()
    assert entry.controller_id == entry.context.controller_id == A
    assert entry.metadata.source_ref == original_source.card_ref
    assert entry.metadata.zone_entry_id == original_source.zone_entry_id
    assert entry.metadata.ability_instance_id == entry.context.ability_instance_id
    assert entry.context.decision_results[0].target == PlayerTarget(C)
    assert entry.context.triggering_player_id == B
    before = _snapshot(game)
    with pytest.raises(ValueError):
        game.step(response, actor=A)
    assert _snapshot(game) == before
    _round(game)
    assert game.state.get_player(C).hp == 4


def test_optional_decline_and_empty_mandatory_choice_are_terminal():
    game, mama, slot = _setup()
    ability = _install(game, slot, selectors=[{"type": "chosen_player", "optional": True}],
                       effect={"type": "deal_damage", "amount": 1})
    _activate_off_turn(game, mama)
    command = DeclineDecision(game.pending_decision.decision_id)
    assert command in game.legal_commands(actor=A)
    result = game.step(command, actor=A)
    assert result.events[0].result.outcome is DecisionOutcome.DECLINED
    assert game.pending_decision is None
    assert game.stack.top().metadata.source_ref == mama
    assert ability.uses == 0

    game, mama, slot = _setup()
    # Supply the selected player through a captured role without an extra prompt.
    ability = _install(game, slot,
                       selectors=[{"type": "triggering_player"}, {"type": "chosen_soul"}],
                       effect={"type": "destroy_soul"})
    _activate_off_turn(game, mama)
    completed = [e.result for e in game.log.events if isinstance(e, DecisionCompleted)]
    assert len(completed) == 1
    assert completed[0].owner_id == B
    assert completed[0].outcome is DecisionOutcome.NO_ELIGIBLE_TARGET
    assert game.pending_decision is None
    assert ability.uses == 0


@pytest.mark.parametrize("return_same_card", [False, True])
def test_covered_and_returned_monster_cannot_answer_old_choice(return_same_card):
    game, mama, slot = _setup()
    _install(game, slot, selectors=[{"type": "chosen_monster"}], effect={"type": "force_attack"})
    _activate_off_turn(game, mama)
    decision = game.pending_decision
    target = next(t for t in decision.candidates if t.slot_index != slot)
    place_monster_card(game, target.slot_index, _ref("cover", FLY), cover=True)
    if return_same_card:
        unregister_monster_abilities(game, game.zones.monster_slots.get(target.slot_index))
        game.zones.monster_slots.remove_top(target.slot_index)
        game.sync_monster_abilities()
        assert game.monster_target(target.slot_index).card_ref == target.card_ref
        assert game.monster_target(target.slot_index).zone_entry_id != target.zone_entry_id

    before = _snapshot(game)
    with pytest.raises(ValueError):
        game.step(ChooseTarget(decision.decision_id, target), actor=A)
    assert _snapshot(game) == before


def test_cursed_psy_horf_distinguishes_item_from_character_activation():
    game, mama, slot = _setup(CURSED_PSY_HORF)
    game.step(PassPriority(), actor=A)
    result = game.step(ActivateCharacterAbility(), actor=B)
    assert any(isinstance(e, CharacterActivated) for e in result.events)
    assert game.stack.top().context.beneficiary_id == B
    assert len(game.stack) == 1
    _round(game)

    _activate_off_turn(game, mama)
    context = game.stack.top().context
    assert context.controller_id == A
    assert context.triggering_player_id == B
    assert context.source.card_ref == game.zones.monster_slots.get(slot).card_ref
    assert isinstance(context.triggering_event, ItemActivated)
    _round(game)
    assert game.state.get_player(B).hp == 4


def test_resolution_stage_enumerates_then_current_souls_for_selected_player():
    game, mama, slot = _setup()
    _install(game, slot, selectors=[{"type": "chosen_player"}],
             effect={"type": "deal_damage", "amount": 1})
    _activate_off_turn(game, mama)
    game.step(ChooseTarget(1, PlayerTarget(C)), actor=A)
    context = game.stack.top().context
    selector = ChosenSoulSelector(stage=BindingStage.RESOLUTION)
    resolver = TargetResolver(game.zone_identities)
    with pytest.raises(TargetResolutionError, match="binds at resolution"):
        resolver.resolve(selector, context, game)
    assert resolver.resolve(selector, context, game, stage=BindingStage.RESOLUTION).candidates == ()
    soul = _ref("new-soul", FLY)
    game.state.get_player(C).souls.append(soul)
    choice = resolver.resolve(selector, context, game, stage=BindingStage.RESOLUTION)
    assert choice.chooser_id == C
    assert choice.candidates[0].card_ref == soul
    assert choice.candidates[0].zone_entry_id is not None


def test_observation_on_later_turn_does_not_change_earlier_captured_roles():
    game, _, slot = _setup()
    ability = _install(game, slot, selectors=[{"type": "controller"}],
                       effect={"type": "deal_damage", "amount": 1})
    first, = game.emit(ItemActivated(B, "item:first"))
    game.state.reset_for_new_turn(C)
    second, = game.emit(ItemActivated(A, "item:second"))
    assert first.active_player_id == first.controller_id == A
    assert first.triggering_player_id == B
    assert second.active_player_id == second.controller_id == C
    assert second.triggering_player_id == A
    assert ability.controller_id == A
    assert game.activate_next_trigger()
    entry = game.stack.top()
    assert entry.controller_id == A
    assert entry.context.selected_targets == (PlayerTarget(A),)
    _round(game)
    assert game.state.get_player(A).hp == 4
    assert game.stack.top().controller_id == C


def test_removed_item_target_is_rejected_without_consuming_decision():
    game, mama, slot = _setup()
    _install(game, slot, selectors=[{"type": "chosen_item"}], effect={"type": "destroy_item"})
    _activate_off_turn(game, mama)
    decision = game.pending_decision
    target, = decision.candidates
    items = game.state.get_player(B).items
    items[:] = [item for item in items if item.card_ref != mama]
    game.retire_play_card(mama, "item")
    game.zones.treasure_discard.add(mama)
    game.assert_card_conservation()
    before = _snapshot(game)
    with pytest.raises(ValueError, match="no longer legal"):
        game.step(ChooseTarget(decision.decision_id, target), actor=A)
    assert _snapshot(game) == before


def test_delegated_decision_owner_is_independent_of_controller_and_priority():
    game, mama, _ = _setup()
    source = game.zone_identities.active_source(mama, zone="item")
    definition = AbilityDefinition.model_validate({
        "ability_id": "delegated",
        "kind": "triggered",
        "trigger": {"type": "event", "event_type": "ItemActivated"},
        "targets": [{"type": "triggering_player"}, {"type": "chosen_soul"}],
        "effects": [{"type": "destroy_soul"}],
    })
    ability = AbilityInstance("delegated:instance", definition, source, B)
    game.event_dispatcher.subscribe(ItemActivated, ability)
    # Move a real physical monster card to the soul area for this contract fixture.
    slot = game.zones.monster_slots.filled_indices()[0]
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    game.zones.monster_slots.remove_top(slot)
    game.state.get_player(C).souls.append(monster.card_ref)
    game.register_play_card("soul", SoulTarget(C, monster.card_ref))
    game.assert_card_conservation()

    game.emit(ItemActivated(C, "item:fixture"))
    assert not game.activate_next_trigger()
    decision = game.pending_decision
    assert decision.owner_id == C
    assert decision.context.controller_id == decision.context.source_controller_id == B
    assert decision.context.active_player_id == game.priority.current() == A
    target, = decision.candidates
    command = ChooseTarget(decision.decision_id, target)
    assert game.legal_commands(actor=C) == [command]
    game.step(command, actor=C)
    assert game.priority.current() == A
    assert game.stack.top().controller_id == B
    _round(game)
    assert monster.card_ref in game.zones.monster_discard.cards
