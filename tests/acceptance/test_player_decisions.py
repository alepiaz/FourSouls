"""R23.1 public decision and immutable context acceptance."""

from dataclasses import FrozenInstanceError, asdict, replace

import pytest

from foursouls.cards.loot import BUTTER_BEAN, LOOT_COIN
from foursouls.cards.monsters import CURSED_PSY_HORF, FLY
from foursouls.cards.treasures import MAMA_MEGA
from foursouls.cli.controller import prompt_action
from foursouls.engine.continuation import (
    ChildResult,
    Complete,
    ContinuationError,
    ExecutionStatus,
    Stop,
    StopReason,
    WaitForChild,
    WaitForDecision,
)
from foursouls.engine.events import (
    CardDiscarded,
    CharacterActivated,
    DecisionCompleted,
    EffectFizzled,
    ItemActivated,
    StackItemCancelled,
    StackItemResolved,
)
from foursouls.engine.printed_sequence import (
    PreparedInstruction,
    PrintedSequence,
    ResolutionChoice,
)
from foursouls.engine.rng import RNG
from foursouls.engine.target_resolver import TargetResolutionError, TargetResolver
from foursouls.model.abilities import (
    AbilityDefinition,
    AbilityInstance,
    ChosenPlayerSelector,
    ChosenSoulSelector,
    DestroySoulEffect,
)
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    ChooseTarget,
    DeclineDecision,
    PassPriority,
    PlayLoot,
)
from foursouls.model.decisions import BindingStage, DecisionOutcome
from foursouls.model.effects import AppendMarkerEffect
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.model.stack_metadata import (
    ActivationMode,
    StackKind,
    StackMetadata,
    StackSourceKind,
)
from foursouls.model.target import (
    HandCardTarget,
    ItemTarget,
    PlayerTarget,
    SoulTarget,
    StackItemTarget,
)
from foursouls.rulesets.common.combat import (
    place_monster_card,
    unregister_monster_abilities,
)
from foursouls.rulesets.common.effects import CancelStackItemEffect
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import complete_turn, reach_action

A, B, C = map(PlayerId, ("A", "B", "C"))


def _ref(name, card_id):
    return CardRef(InstanceId(name), card_id)


def _round(game):
    events = []
    for _ in game.state.turn_order:
        events.extend(game.step(PassPriority(), actor=game.priority.current()).events)
    return events


def _setup(monster_id=FLY, *, bonus_loot=None, loot_count=10):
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
        loot_cards=[_ref(f"loot-{i}", LOOT_COIN) for i in range(loot_count)],
        treasure_cards=[],
        monster_cards=[source, other],
        rng=RNG(seed=4),
        check_conservation=True,
    )
    reach_action(game)
    slot = next(
        i
        for i in game.zones.monster_slots.filled_indices()
        if game.zones.monster_slots.get(i).card_ref == source
    )
    return game, mama, slot


def _install(game, slot, *, selectors, effect, following=()):
    """Attach a test-only definition to the existing physical monster."""
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = (
        AbilityDefinition.model_validate(
            {
                "ability_id": "decision_fixture",
                "kind": "triggered",
                "trigger": {"type": "event", "event_type": "ItemActivated"},
                "targets": selectors,
                "effects": [effect, *following],
            }
        ),
    )
    game.sync_monster_abilities()
    return game.event_dispatcher.subscriptions_for(ItemActivated)[0].ability


def test_printed_trigger_finishes_before_pending_damage_resolves():
    game, mama, slot = _setup()
    _install(
        game,
        slot,
        selectors=[{"type": "triggering_player"}],
        effect={"type": "deal_damage", "amount": 2},
        following=({"type": "heal", "amount": 1},),
    )
    _activate_off_turn(game, mama)
    item, trigger = game.stack.items()
    assert trigger.context.controller_id == A
    assert trigger.metadata.ability_id == "decision_fixture"
    game.state.get_player(B).hp = 5
    events = _round(game)
    assert game.state.get_player(B).hp == 5
    assert game.stack.top().metadata.kind is StackKind.ABILITY_DAMAGE
    _round(game)
    assert game.state.get_player(B).hp == 3
    assert game.stack.items() == (item,)
    assert [
        event.stack_id for event in events if isinstance(event, StackItemResolved)
    ] == [
        trigger.stack_id,
    ]
    game.assert_card_conservation()


def test_cancelled_printed_trigger_suppresses_all_instructions():
    game, mama, slot = _setup()
    ability = _install(
        game,
        slot,
        selectors=[{"type": "triggering_player"}],
        effect={"type": "deal_damage", "amount": 2},
        following=({"type": "grant_deck_attack"},),
    )
    _activate_off_turn(game, mama)
    activation, trigger = game.stack.items()
    cancel = CancelStackItemEffect(trigger.stack_id, game.stack, game.log)
    game.push_to_stack(
        controller_id=A,
        metadata=StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES),
        effect=cancel,
    )
    events = _round(game)
    assert [
        event.stack_id for event in events if isinstance(event, StackItemCancelled)
    ] == [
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
    ability = _install(
        game,
        slot,
        selectors=[{"type": "triggering_player"}],
        effect={"type": "deal_damage", "amount": 2},
        following=({"type": "heal", "amount": 1},),
    )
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
    _round(game)
    assert game.state.get_player(B).hp == 5 and game.state.get_player(C).hp == 3
    _round(game)
    _round(game)
    assert game.state.get_player(B).hp == 3 and game.state.get_player(C).hp == 3
    game.assert_card_conservation()


def test_invalid_pre_stack_target_fizzles_before_first_instruction():
    game, mama, slot = _setup()
    _install(
        game,
        slot,
        selectors=[{"type": "chosen_monster"}],
        effect={"type": "grant_deck_attack"},
        following=({"type": "force_attack"},),
    )
    _activate_off_turn(game, mama)
    decision = game.pending_decision
    target = next(
        candidate for candidate in decision.candidates if candidate.slot_index != slot
    )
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
    (entry,) = game.stack.items()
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
    assert any(
        isinstance(event, StackItemResolved) and event.stack_id == entry.stack_id
        for event in events
    )
    assert game.state.get_player(A).hp == game.state.get_player(B).hp == 5
    assert item in game.state.get_player(A).items and item.is_tapped
    game.assert_card_conservation()


def test_yaml_one_use_item_resolves_as_one_activation():
    game, mama, _ = _setup()
    _activate_off_turn(game, mama)
    (entry,) = game.stack.items()
    assert tuple(effect.type for effect in entry.effect.definitions) == (
        "destroy_source",
        "tap_effect",
    )
    events = [*_round(game), *_order_monsters(game)]
    assert [
        event.stack_id for event in events if isinstance(event, StackItemResolved)
    ] == [
        entry.stack_id,
    ]
    # The activation resolves once and leaves one damage entry per recipient.
    waiting = game.stack.items()
    assert {item.metadata.kind for item in waiting} == {StackKind.ABILITY_DAMAGE}
    assert len(waiting) == 5
    assert game.state.get_player(A).hp == game.state.get_player(B).hp == 5
    while not game.stack.empty():
        _round(game)
    assert [game.state.get_player(seat).hp for seat in (A, B, C)] == [2, 2, 2]
    assert game.zones.treasure_discard.cards.count(mama) == 1
    game.assert_card_conservation()


def test_butter_bean_cancels_entire_one_use_activation_without_refund():
    bean = _ref("bean", BUTTER_BEAN)
    game, mama, _ = _setup(bonus_loot=bean)
    _activate_off_turn(game, mama)
    (activation,) = game.stack.items()
    cancel = PlayLoot(bean, StackItemTarget(activation.stack_id))
    game.step(PassPriority(), actor=B)
    game.step(PassPriority(), actor=C)
    assert cancel in [action.command for action in game.get_legal_actions(actor=A)]
    game.step(cancel, actor=A)
    events = _round(game)
    assert [
        event.stack_id for event in events if isinstance(event, StackItemCancelled)
    ] == [
        activation.stack_id,
    ]
    assert game.stack.empty()
    assert game.state.get_player(B).hp == 5
    assert any(
        item.card_ref == mama and item.is_tapped
        for item in game.state.get_player(B).items
    )
    assert not game.zones.treasure_discard.cards
    assert game.zones.loot_discard.cards.count(bean) == 1
    assert game.state.turn_flags.loot_plays_used == 1
    game.assert_card_conservation()


def test_sequence_adapter_returns_waits_and_resumes_the_same_instruction():
    game, mama, slot = _setup()
    _install(
        game,
        slot,
        selectors=[{"type": "triggering_player"}],
        effect={"type": "deal_damage", "amount": 2},
        following=({"type": "heal", "amount": 1}, {"type": "grant_deck_attack"}),
    )
    _activate_off_turn(game, mama)
    item = game.stack.pop()
    sequence = item.effect
    execution = sequence.start(item, game)
    entry = item.stack_id
    child = game.stack.push(
        controller_id=A,
        effect=AppendMarkerEffect("unused"),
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
            return WaitForDecision(
                game.ability_engine.resolution_decision(
                    ChosenPlayerSelector(stage=BindingStage.RESOLUTION),
                    frame.context,
                    game,
                    stack_id=entry,
                )
            )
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
        decision,
        ChooseTarget(decision.decision_id, PlayerTarget(B)),
        A,
        game,
    )
    execution.receive_decision(entry, result)
    assert (
        sequence.advance(execution, entry, game, run=run).status
        is ExecutionStatus.WAITING_CHILD
    )
    child_frame = execution.start_child(
        entry, child, ("scripted-roll",), game.priority.snapshot()
    )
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


def _order_monsters(game):
    """Take Mama Mega's monsters in the order offered."""
    events = []
    while (decision := game.pending_decision) is not None:
        command = game.legal_commands(actor=decision.owner_id)[0]
        events.extend(game.step(command, actor=decision.owner_id).events)
    return events


def _snapshot(game):
    pending = game.ability_engine.trigger_queue.peek()
    return (
        game.pending_decision,
        pending.next_selector_index if pending else None,
        pending.ability.uses if pending else None,
        game.ability_engine._next_decision_id,
        tuple(game.log.events),
        game.rng._r.getstate(),
        game.stack.items(),
        game.priority.current(),
        frozenset(game.priority.passed),
        asdict(game.state),
        game.execution_frames(),
    )


def test_ordinary_command_requires_the_explicit_actor_to_hold_priority():
    game, _, _ = _setup()
    owner = game.acting_seat
    other = next(seat for seat in game.state.turn_order if seat != owner)
    command = next(
        action.command
        for action in game.get_legal_actions(actor=owner)
        if isinstance(action.command, PassPriority)
    )
    before = _snapshot(game)
    with pytest.raises(ValueError, match="authorized acting seat"):
        game.step(command, actor=other)
    assert _snapshot(game) == before

    game.step(command, actor=owner)
    assert game.acting_seat != owner


def _move_monster_to_souls(game, slot, seat):
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    game.zones.monster_slots.remove_top(slot)
    game.state.get_player(seat).souls.append(monster.card_ref)
    return game.register_play_card("soul", SoulTarget(seat, monster.card_ref))


def test_public_resolution_choice_delegates_to_live_soul_owner_with_stale_rejection():
    from foursouls.diagnostics import _digest, _summary

    def play():
        game, mama, slot = _setup()
        _install(
            game,
            slot,
            selectors=[
                {"type": "chosen_player"},
                {"type": "chosen_soul", "stage": "resolution"},
            ],
            effect={"type": "destroy_soul"},
        )
        _activate_off_turn(game, mama)
        placement = game.pending_decision
        assert placement.owner_id == A and placement.stage is BindingStage.PRE_STACK
        game.step(ChooseTarget(placement.decision_id, PlayerTarget(B)), actor=A)
        item = game.stack.top()
        assert game.pending_decision is None
        first, second = tuple(
            _move_monster_to_souls(game, candidate_slot, B)
            for candidate_slot in game.zones.monster_slots.filled_indices()
        )
        history = [_digest(_summary(game))]
        events = _round(game)
        assert all(not isinstance(event, StackItemResolved) for event in events)
        pending = game.pending_decision
        assert pending.owner_id == B and pending.context.controller_id == A
        assert (
            pending.stack_id == item.stack_id
            and pending.stage is BindingStage.RESOLUTION
        )
        assert pending.candidates == (first, second)
        assert pending.decision_id == placement.decision_id + 1
        assert game.priority.all_passed()
        assert game.get_legal_actions(actor=A) == []
        assert [action.command for action in game.get_legal_actions(actor=B)] == [
            ChooseTarget(pending.decision_id, target) for target in pending.candidates
        ]
        history.append(
            _digest(
                {"state": _summary(game), "events": [asdict(event) for event in events]}
            )
        )

        game.retire_play_card(first.card_ref, "soul")
        game.register_play_card("soul", SoulTarget(B, first.card_ref))
        snapshot = _snapshot(game)
        valid = ChooseTarget(pending.decision_id, second)
        for command, actor in (
            (valid, A),
            (valid, None),
            (PassPriority(), B),
            (ChooseTarget(placement.decision_id, second), B),
            (ChooseTarget(pending.decision_id, first), B),
            (DeclineDecision(pending.decision_id), B),
        ):
            with pytest.raises(ValueError):
                game.step(command, actor=actor)
            assert _snapshot(game) == snapshot
        assert [action.command for action in game.get_legal_actions(actor=B)] == [valid]
        result = game.step(valid, actor=B)
        assert [
            event.stack_id
            for event in result.events
            if isinstance(event, StackItemResolved)
        ] == [
            item.stack_id,
        ]
        assert game.state.get_player(B).souls == [first.card_ref]
        assert game.zones.monster_discard.cards.count(second.card_ref) == 1
        assert game.pending_decision is None and not game.execution_frames()
        assert game.priority.current() == A and not game.priority.passed
        snapshot = _snapshot(game)
        with pytest.raises(ValueError):
            game.step(valid, actor=B)
        assert _snapshot(game) == snapshot
        history.append(
            _digest(
                {
                    "state": _summary(game),
                    "command": asdict(valid),
                    "events": [asdict(event) for event in result.events],
                }
            )
        )
        game.assert_card_conservation()
        return history

    assert play() == play()


@pytest.mark.parametrize("empty", [True, False])
def test_resolution_empty_candidates_and_explicit_decline_are_distinct(empty):
    game, mama, slot = _setup()
    _install(
        game,
        slot,
        selectors=[
            {"type": "triggering_player"},
            {"type": "chosen_soul", "stage": "resolution", "optional": not empty},
        ],
        effect={"type": "destroy_soul"},
    )
    _activate_off_turn(game, mama)
    item = game.stack.top()
    if not empty:
        soul = _move_monster_to_souls(game, slot, B)
    events = _round(game)
    outcome = DecisionOutcome.NO_ELIGIBLE_TARGET
    if not empty:
        assert game.pending_decision.owner_id == B
        events = game.step(
            DeclineDecision(game.pending_decision.decision_id), actor=B
        ).events
        outcome = DecisionOutcome.DECLINED
        assert game.state.get_player(B).souls == [soul.card_ref]
    assert [
        event.result.outcome for event in events if isinstance(event, DecisionCompleted)
    ] == [outcome]
    assert [
        event.stack_id for event in events if isinstance(event, StackItemResolved)
    ] == [item.stack_id]
    assert game.pending_decision is None and not game.execution_frames()
    game.assert_card_conservation()


@pytest.mark.parametrize(
    ("opens_priority", "removed"), [(False, False), (True, False), (True, True)]
)
def test_public_child_decision_delivers_its_result_to_parent_once(
    opens_priority, removed
):
    game, _, slot = _setup()
    source = game.zones.monster_slots.get(slot)
    context = game.capture_activation(
        game.zone_identities.active_source(source.card_ref, zone="monster_slot"),
        controller=A,
        target=game.monster_target(slot),
    )
    metadata = StackMetadata(StackKind.SYSTEM, StackSourceKind.RULES)

    class Parent(PrintedSequence):
        def advance(self, execution, stack_id, game):
            def run(frame, key, response):
                if key == "before":
                    with pytest.raises(ValueError, match="reentrant game command"):
                        game.step(PassPriority())
                    game.state.debug_markers.append(key)
                    return Complete()
                if response is None:
                    child = game.push_to_stack(
                        controller_id=B,
                        metadata=metadata,
                        label="scripted child",
                        context=replace(frame.context, controller_id=B),
                        effect=PrintedSequence(
                            (
                                ResolutionChoice(
                                    ChosenPlayerSelector(stage=BindingStage.RESOLUTION)
                                ),
                                PreparedInstruction(
                                    "child", AppendMarkerEffect("child")
                                ),
                            )
                        ),
                    )
                    return WaitForChild(child.stack_id, opens_priority)
                assert isinstance(response, ChildResult)
                assert (
                    response.parent_stack_id == stack_id
                    and game.priority.snapshot() == frame.priority
                )
                if removed:
                    assert response.outcome == Stop(StopReason.CANCELLED)
                    game.state.debug_markers.append("cancelled")
                else:
                    assert response.outcome == Complete(True)
                    game.state.debug_markers.append("after")
                return Complete()

            return super().advance(execution, stack_id, game, run=run)

    root = game.push_to_stack(
        controller_id=A,
        metadata=metadata,
        context=context,
        effect=Parent(
            tuple(
                PreparedInstruction(key, AppendMarkerEffect(key))
                for key in ("before", "child_result")
            )
        ),
    )
    events = _round(game)
    assert not any(isinstance(event, StackItemResolved) for event in events)
    assert game.state.debug_markers == ["before"]
    if opens_priority:
        assert game.pending_decision is None and game.priority.current() == B
        assert not game.priority.passed
        if removed:
            child_entry = game.stack.top()

            class DrainChild:
                def validate(self, state):
                    return True

                def apply(self, state):
                    game.stack.remove(child_entry.stack_id)
                    game.log.append(
                        EffectFizzled(
                            stack_id=child_entry.stack_id,
                            reason="fixture_drain",
                            label=child_entry.label,
                        )
                    )

            game.push_to_stack(
                controller_id=B,
                effect=DrainChild(),
                metadata=StackMetadata(StackKind.SYNTHETIC_TEST, StackSourceKind.RULES),
            )
            events = _round(game)
            assert game.state.debug_markers == ["before", "cancelled"]
            assert not game.execution_frames() and game.pending_decision is None
            assert (
                sum(
                    isinstance(event, EffectFizzled)
                    and event.stack_id == child_entry.stack_id
                    for event in events
                )
                == 1
            )
            assert (
                sum(
                    isinstance(event, StackItemResolved)
                    and event.stack_id == root.stack_id
                    for event in events
                )
                == 1
            )
            game.assert_card_conservation()
            return
        _round(game)
    else:
        assert game.priority.all_passed()
    choice = game.pending_decision
    parent, child = game.execution_frames()
    assert (
        parent.stack_id == root.stack_id
        and parent.status is ExecutionStatus.WAITING_CHILD
    )
    assert child.parent_stack_id == root.stack_id and child.stack_id == choice.stack_id
    assert choice.owner_id == B
    command = ChooseTarget(choice.decision_id, PlayerTarget(C))
    events = game.step(command, actor=B).events
    assert game.state.debug_markers == ["before", "child", "after"]
    assert [
        event.stack_id for event in events if isinstance(event, StackItemResolved)
    ] == [
        child.stack_id,
        root.stack_id,
    ]
    assert not game.execution_frames() and game.priority.current() == A
    with pytest.raises(ValueError):
        game.step(command, actor=B)
    assert game.state.debug_markers == ["before", "child", "after"]
    game.assert_card_conservation()


def test_consecutive_resolution_decisions_keep_prior_instruction_and_owner(monkeypatch):
    game, _, slot = _setup()
    source = game.zones.monster_slots.get(slot)
    source_target = game.monster_target(slot)
    context = game.capture_activation(
        game.zone_identities.active_source(source.card_ref, zone="monster_slot"),
        controller=A,
        target=source_target,
    )

    class GrantFixtureSoul:
        def validate(self, state):
            return True

        def apply(self, state):
            _move_monster_to_souls(game, slot, C)
            state.debug_markers.append("grant")

    stage = BindingStage.RESOLUTION
    item = game.push_to_stack(
        controller_id=A,
        context=context,
        metadata=StackMetadata(StackKind.SYSTEM, StackSourceKind.RULES),
        effect=PrintedSequence(
            (
                PreparedInstruction("grant", GrantFixtureSoul()),
                ResolutionChoice(ChosenPlayerSelector(stage=stage)),
                ResolutionChoice(ChosenSoulSelector(stage=stage)),
                DestroySoulEffect(),
            )
        ),
    )
    _round(game)
    first = game.pending_decision
    assert first.owner_id == A and game.state.debug_markers == ["grant"]
    first_command = ChooseTarget(first.decision_id, PlayerTarget(C))
    game.step(first_command, actor=A)
    second = game.pending_decision
    assert second.owner_id == C and second.context.controller_id == A
    assert game.pass_if_forced() is None
    observer = game.observe(A)
    assert observer.acting == C and observer.priority == A
    assert observer.decision is None and observer.actions == ()
    view = game.observe(C)
    assert view.decision is not None and view.decision.owner == C
    monkeypatch.setattr("builtins.input", lambda _: "1")
    offered = prompt_action(view)
    assert offered is not None
    (target,) = second.candidates
    assert target.card_ref == source.card_ref
    before = _snapshot(game)
    with pytest.raises(ValueError):
        game.step(first_command, actor=A)
    assert _snapshot(game) == before
    assert offered.command == ChooseTarget(second.decision_id, target)
    events = game.step(offered.command, actor=C).events
    assert game.state.debug_markers == ["grant"]
    assert not game.state.get_player(C).souls
    assert [
        event.stack_id for event in events if isinstance(event, StackItemResolved)
    ] == [
        item.stack_id,
    ]
    assert game.pending_decision is None and not game.execution_frames()
    game.assert_card_conservation()


def test_item_activation_opens_authorized_public_choice_then_resolves():
    game, mama, slot = _setup()
    ability = _install(
        game,
        slot,
        selectors=[{"type": "chosen_player"}],
        effect={"type": "deal_damage", "amount": 1},
    )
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
        (response, B),
        (response, None),
        (ChooseTarget(999, response.target), A),
        (ChooseTarget(1, PlayerTarget(PlayerId("unknown"))), A),
        (DeclineDecision(1), A),
        (PassPriority(), A),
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
    _round(game)
    assert game.state.get_player(C).hp == 4


def test_optional_decline_and_empty_mandatory_choice_are_terminal():
    game, mama, slot = _setup()
    ability = _install(
        game,
        slot,
        selectors=[{"type": "chosen_player", "optional": True}],
        effect={"type": "deal_damage", "amount": 1},
    )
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
    ability = _install(
        game,
        slot,
        selectors=[{"type": "triggering_player"}, {"type": "chosen_soul"}],
        effect={"type": "destroy_soul"},
    )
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
    _install(
        game,
        slot,
        selectors=[{"type": "chosen_monster"}],
        effect={"type": "force_attack"},
    )
    _activate_off_turn(game, mama)
    decision = game.pending_decision
    target = next(t for t in decision.candidates if t.slot_index != slot)
    place_monster_card(game, target.slot_index, _ref("cover", FLY), cover=True)
    if return_same_card:
        unregister_monster_abilities(
            game, game.zones.monster_slots.get(target.slot_index)
        )
        game.zones.monster_slots.remove_top(target.slot_index)
        game.sync_monster_abilities()
        assert game.monster_target(target.slot_index).card_ref == target.card_ref
        assert (
            game.monster_target(target.slot_index).zone_entry_id != target.zone_entry_id
        )

    before = _snapshot(game)
    with pytest.raises(ValueError):
        game.step(ChooseTarget(decision.decision_id, target), actor=A)
    assert _snapshot(game) == before


def test_cursed_psy_horf_distinguishes_item_from_character_activation():
    game, mama, slot = _setup(CURSED_PSY_HORF)
    game.step(PassPriority(), actor=A)
    game.state.get_player(B).character.untap()  # Charged from a previous turn.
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
    damage = game.stack.top()
    assert damage.metadata.kind is StackKind.ABILITY_DAMAGE
    assert damage.metadata.source_ref == context.source.card_ref
    assert damage.metadata.zone_entry_id == context.source.zone_entry_id
    assert game.state.get_player(B).hp == 5
    _round(game)
    assert game.state.get_player(B).hp == 4


def test_resolution_stage_enumerates_then_current_souls_for_selected_player():
    game, mama, slot = _setup()
    _install(
        game,
        slot,
        selectors=[{"type": "chosen_player"}],
        effect={"type": "deal_damage", "amount": 1},
    )
    _activate_off_turn(game, mama)
    game.step(ChooseTarget(1, PlayerTarget(C)), actor=A)
    context = game.stack.top().context
    selector = ChosenSoulSelector(stage=BindingStage.RESOLUTION)
    resolver = TargetResolver(game.zone_identities)
    with pytest.raises(TargetResolutionError, match="binds at resolution"):
        resolver.resolve(selector, context, game)
    assert (
        resolver.resolve(
            selector, context, game, stage=BindingStage.RESOLUTION
        ).candidates
        == ()
    )
    soul = _ref("new-soul", FLY)
    game.state.get_player(C).souls.append(soul)
    choice = resolver.resolve(selector, context, game, stage=BindingStage.RESOLUTION)
    assert choice.chooser_id == C
    assert choice.candidates[0].card_ref == soul
    assert choice.candidates[0].zone_entry_id is not None


def test_observation_on_later_turn_does_not_change_earlier_captured_roles():
    game, _, slot = _setup()
    ability = _install(
        game,
        slot,
        selectors=[{"type": "controller"}],
        effect={"type": "deal_damage", "amount": 1},
    )
    (first,) = game.emit(ItemActivated(B, "item:first"))
    game.state.reset_for_new_turn(C)
    (second,) = game.emit(ItemActivated(A, "item:second"))
    assert first.active_player_id == first.controller_id == A
    assert first.triggering_player_id == B
    assert second.active_player_id == second.controller_id == C
    assert second.triggering_player_id == A
    assert ability.controller_id == A
    assert game.activate_next_trigger()
    entry, later = game.stack.items()
    assert entry.controller_id == A
    assert entry.context.selected_targets == (PlayerTarget(A),)
    assert later.controller_id == C
    assert later.context.selected_targets == (PlayerTarget(C),)
    _round(game)
    _round(game)
    assert game.state.get_player(C).hp == 4
    assert game.state.get_player(A).hp == 5
    _round(game)
    _round(game)
    assert game.state.get_player(A).hp == 4


def test_removed_item_target_is_rejected_without_consuming_decision():
    game, mama, slot = _setup()
    _install(
        game, slot, selectors=[{"type": "chosen_item"}], effect={"type": "destroy_item"}
    )
    _activate_off_turn(game, mama)
    decision = game.pending_decision
    (target,) = decision.candidates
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
    definition = AbilityDefinition.model_validate(
        {
            "ability_id": "delegated",
            "kind": "triggered",
            "trigger": {"type": "event", "event_type": "ItemActivated"},
            "targets": [{"type": "triggering_player"}, {"type": "chosen_soul"}],
            "effects": [{"type": "destroy_soul"}],
        }
    )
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
    (target,) = decision.candidates
    command = ChooseTarget(decision.decision_id, target)
    assert game.legal_commands(actor=C) == [command]
    game.step(command, actor=C)
    assert game.priority.current() == A
    assert game.stack.top().controller_id == B
    _round(game)
    assert monster.card_ref in game.zones.monster_discard.cards


def test_turn_started_listener_resolves_before_loot_for_new_active_player():
    from foursouls.engine.events import TurnStarted

    game, _, slot = _setup(loot_count=12)
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = (
        AbilityDefinition.model_validate(
            {
                "ability_id": "start_damage",
                "kind": "triggered",
                "trigger": {"type": "event", "event_type": "TurnStarted"},
                "targets": [{"type": "triggering_player"}],
                "effects": [{"type": "deal_damage", "amount": 1}],
            }
        ),
    )
    game.sync_monster_abilities()
    before = len(game.state.get_player(B).hand)
    complete_turn(game)
    trigger = game.stack.top()
    assert isinstance(trigger.context.triggering_event, TurnStarted)
    assert trigger.context.triggering_player_id == B
    _round(game)
    _round(game)
    assert game.state.get_player(B).hp == 4
    assert len(game.state.get_player(B).hand) == before
    _round(game)
    assert len(game.state.get_player(B).hand) == before + 1


def test_end_trigger_resolves_for_old_seat_before_cleanup_and_rotation():
    from foursouls.engine.events import TurnEnding
    from foursouls.model.commands import EndTurn

    game, _, slot = _setup()
    monster = game.zones.monster_slots.get(slot)
    unregister_monster_abilities(game, monster)
    monster.abilities = (
        AbilityDefinition.model_validate(
            {
                "ability_id": "end_skip_next",
                "kind": "triggered",
                "trigger": {"type": "event", "event_type": "TurnEnding"},
                "targets": [{"type": "triggering_player"}],
                "effects": [{"type": "extra_turn"}],
            }
        ),
    )
    game.sync_monster_abilities()
    game.state.get_player(A).hp = 2
    game.step(EndTurn(), actor=A)
    _round(game)
    trigger = game.stack.top()
    assert isinstance(trigger.context.triggering_event, TurnEnding)
    assert trigger.context.triggering_player_id == A
    assert game.state.active_player_id == A
    assert game.state.get_player(A).hp == 2
    _round(game)
    assert game.state.turn_number == 1
    _round(game)
    assert game.state.active_player_id == A
    assert game.state.turn_number == 2
    assert game.state.get_player(A).hp == 5


def test_forced_end_preserves_an_unrelated_entry_until_it_resolves():
    from foursouls.model.phase import Phase

    game, mama, slot = _setup()
    ability = _install(game, slot, selectors=[], effect={"type": "force_end_turn"})
    _activate_off_turn(game, mama)
    underneath, trigger = game.stack.items()
    assert trigger.metadata.ability_id == ability.definition.ability_id
    _round(game)
    assert game.state.phase is Phase.END
    assert game.state.active_player_id == A
    assert game.stack.items() == (underneath,)
    _round(game)
    _order_monsters(game)
    while not game.stack.empty():  # the damage and deaths it left on the stack
        _round(game)
    assert game.state.active_player_id == A
    _round(game)
    assert game.state.active_player_id == B


def test_delegated_hand_discard_is_private_and_moves_the_selected_copy():
    game, mama, slot = _setup()
    _install(
        game,
        slot,
        selectors=[{"type": "triggering_player"}],
        effect={"type": "discard_loot_from_hand"},
    )
    _activate_off_turn(game, mama)
    _round(game)
    owner = game.state.get_player(B)
    before = tuple(owner.hand)
    assert len(before) > 1 and before[0].card_id == before[1].card_id
    decision = game.pending_decision
    assert decision.owner_id == B
    assert game.observe(B).decision is not None
    assert game.observe(A).decision is None
    assert game.observe(C).decision is None
    assert game.get_legal_actions(actor=A) == []
    offered = [action.command for action in game.get_legal_actions(actor=B)]
    assert offered == [
        ChooseTarget(decision.decision_id, HandCardTarget(B, card)) for card in before
    ]
    chosen = offered[1]
    with pytest.raises(ValueError):
        game.step(chosen, actor=A)
    with pytest.raises(ValueError):
        game.step(replace(chosen, decision_id=decision.decision_id + 1), actor=B)
    assert tuple(owner.hand) == before
    assert not game.zones.loot_discard.cards

    result = game.step(chosen, actor=B)
    assert (
        len([event for event in result.events if isinstance(event, CardDiscarded)]) == 1
    )
    assert tuple(owner.hand) == before[:1] + before[2:]
    assert game.zones.loot_discard.cards == [before[1]]
    assert not any(
        isinstance(event, DecisionCompleted) for event in game.observe(A).events
    )
    game.assert_card_conservation()


def test_delegated_hand_discard_continues_when_the_hand_is_empty():
    game, mama, slot = _setup(loot_count=0)
    _install(
        game,
        slot,
        selectors=[{"type": "triggering_player"}],
        effect={"type": "discard_loot_from_hand"},
        following=({"type": "deal_damage", "amount": 1},),
    )
    _activate_off_turn(game, mama)
    events = _round(game)
    assert game.pending_decision is None
    assert not any(isinstance(event, CardDiscarded) for event in events)
    assert game.stack.top().metadata.kind is StackKind.ABILITY_DAMAGE
    game.assert_card_conservation()


@pytest.mark.parametrize(
    ("kind", "trigger"),
    [
        ("activated", None),
        ("static", None),
        ("replacement", {"type": "event", "event_type": "CoinsWouldBeGained"}),
    ],
)
def test_delegated_hand_discard_requires_a_triggered_ability(kind, trigger):
    with pytest.raises(ValueError, match="requires a triggered ability"):
        AbilityDefinition.model_validate(
            {
                "ability_id": "discard_fixture",
                "kind": kind,
                "trigger": trigger,
                "effects": [{"type": "discard_loot_from_hand"}],
            }
        )
