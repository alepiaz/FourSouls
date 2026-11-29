from dataclasses import FrozenInstanceError

import pytest

from foursouls.cli.app import build_demo_game
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.continuation import (
    ChildResult,
    Complete,
    Continuation,
    ContinuationError,
    ExecutionStatus,
    Stop,
    StopReason,
    WaitForChild,
    WaitForDecision,
)
from foursouls.engine.target_resolver import TargetResolutionError, TargetResolver
from foursouls.model.abilities import (
    AbilityContext,
    ChosenPlayerSelector,
    ChosenSoulSelector,
    SourceSelector,
)
from foursouls.model.commands import ChooseTarget, DeclineDecision
from foursouls.model.decisions import BindingStage, DecisionOutcome, DecisionResult
from foursouls.model.effects import AppendMarkerEffect
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.model.target import PlayerTarget, SoulTarget
from foursouls.rulesets.common.combat import (
    place_monster_card,
    unregister_monster_abilities,
)


def setup_execution(*instructions):
    game = build_demo_game(seed=0)
    player, _ = game.state.turn_order
    monster = game.zones.monster_slots.get(0)
    source = game.zone_identities.active_source(monster.card_ref, zone="monster_slot")
    context = AbilityContext("fixture:1", source, player, ability_id="fixture")
    game.stack.push(
        controller_id=player,
        context=context,
        effect=AppendMarkerEffect("unused"),
        metadata=StackMetadata(
            StackKind.TRIGGERED_ABILITY,
            StackSourceKind.MONSTER,
            source.card_ref,
            zone_entry_id=source.zone_entry_id,
            ability_id=context.ability_id,
            ability_instance_id=context.ability_instance_id,
        ),
    )
    item = game.stack.pop()
    return (
        game,
        Continuation(item, instructions, game.priority.snapshot()),
        item.stack_id,
    )


def child_entry(game):
    game.stack.push(
        controller_id=game.state.active_player_id,
        effect=AppendMarkerEffect("unused"),
        metadata=StackMetadata(StackKind.SYSTEM, StackSourceKind.RULES),
    )
    return game.stack.pop()


def test_order_reentry_and_deterministic_inspection():
    digests = []
    for _ in range(2):
        game, execution, entry = setup_execution("first", "second", "third")
        initial = execution.frame(entry)
        assert initial.stack_id == entry
        assert initial.status is ExecutionStatus.READY
        assert initial.cursor == 0 and initial.completed == ()
        with pytest.raises(FrozenInstanceError):
            initial.context.controller_id = game.state.turn_order[1]
        calls = []

        def run(frame, key, response):
            assert len(calls) < 3, "driver dispatched more than the sequence length"
            calls.append(key)
            assert frame.status is ExecutionStatus.RUNNING and response is None
            if key == "first":
                before = execution.frames()
                with pytest.raises(ContinuationError, match="reentrant"):
                    execution.advance(entry, run)
                with pytest.raises(ContinuationError, match="reentrant"):
                    execution.receive_child(entry, entry + 1)
                assert execution.frames() == before
            AppendMarkerEffect(key).apply(game.state)
            return Complete(key)

        done = execution.advance(entry, run)
        assert calls == game.state.debug_markers == ["first", "second", "third"]
        assert done.cursor == 3 and done.status is ExecutionStatus.COMPLETED
        assert done.completed == (
            Complete("first"),
            Complete("second"),
            Complete("third"),
        )
        assert done.outcome == Complete("third")
        assert game.priority.snapshot() == initial.priority
        with pytest.raises(ContinuationError):
            execution.advance(entry, run)
        assert execution.frame(entry) is done
        digests.append(_digest(_summary(game, continuation=execution)["execution"]))
    assert digests[0] == digests[1]


def test_delegated_choices_bind_live_options_and_consume_once():
    game, execution, entry = setup_execution(
        "mark", "choose-player", "grant-soul", "choose-soul", "end"
    )
    original = execution.frame(entry).context
    controller, delegate = game.state.turn_order
    stage = BindingStage.RESOLUTION
    engine = game.ability_engine
    calls = []
    player = game.state.get_player(delegate)

    def run(frame, key, response):
        calls.append((key, response))
        if response is not None:
            return Complete()
        if key == "choose-player":
            return WaitForDecision(
                engine.resolution_decision(
                    ChosenPlayerSelector(stage=stage),
                    frame.context,
                    game,
                    stack_id=entry,
                )
            )
        if key == "grant-soul":
            assert not player.souls
            monster = game.zones.monster_slots.get(1)
            unregister_monster_abilities(game, monster)
            game.zones.monster_slots.remove_top(1)
            player.souls.append(monster.card_ref)
            return Complete()
        if key == "choose-soul":
            selection = frame.received[0].result.target
            return WaitForDecision(
                engine.resolution_decision(
                    ChosenSoulSelector(stage=stage),
                    frame.context,
                    game,
                    stack_id=entry,
                    selected_targets=(selection,),
                )
            )
        return Complete(key)

    waiting = execution.advance(entry, run)
    first = waiting.waiting.decision
    command = ChooseTarget(first.decision_id, PlayerTarget(delegate))
    assert waiting.cursor == 1 and waiting.completed == (Complete("mark"),)
    assert first.owner_id == controller
    with pytest.raises(TargetResolutionError, match="wrong player"):
        engine.validate_decision_response(first, command, delegate, game)
    with pytest.raises(ContinuationError, match="different interruption"):
        execution.receive_decision(
            entry, DecisionResult(22, controller, DecisionOutcome.DECLINED)
        )
    with pytest.raises(ContinuationError, match="only ready"):
        execution.advance(entry, run)
    assert execution.frame(entry) is waiting
    first_result = engine.validate_decision_response(first, command, controller, game)
    ready = execution.receive_decision(entry, first_result)
    with pytest.raises(ContinuationError):
        execution.receive_decision(entry, first_result)
    assert execution.frame(entry) is ready

    waiting = execution.advance(entry, run)
    second = waiting.waiting.decision
    assert second.decision_id == first.decision_id + 1
    assert second.owner_id == delegate and waiting.context is original
    assert second.context.controller_id == controller
    assert waiting.cursor == 3
    (target,) = second.candidates
    assert isinstance(target, SoulTarget) and target.card_ref == player.souls[0]
    game.assert_card_conservation()
    with pytest.raises(ContinuationError):
        execution.receive_decision(entry, first_result)
    with pytest.raises(ContinuationError, match="incompatible"):
        execution.receive_decision(
            entry,
            DecisionResult(
                second.decision_id,
                delegate,
                DecisionOutcome.SELECTED,
                PlayerTarget(controller),
            ),
        )

    response = ChooseTarget(second.decision_id, target)
    execution.receive_decision(
        entry, engine.validate_decision_response(second, response, delegate, game)
    )
    done = execution.advance(entry, run)
    assert done.status is ExecutionStatus.COMPLETED
    assert [key for key, _ in calls] == [
        "mark",
        "choose-player",
        "choose-player",
        "grant-soul",
        "choose-soul",
        "choose-soul",
        "end",
    ]
    assert [(r.cursor, r.result.target) for r in done.received] == [
        (1, first_result.target),
        (3, target),
    ]
    assert game.priority.snapshot() == done.priority
    game.assert_card_conservation()


def test_resolution_response_rejects_a_stale_incarnation():
    game, execution, entry = setup_execution("choose-soul")
    controller = game.state.active_player_id
    monster = game.zones.monster_slots.get(1)
    unregister_monster_abilities(game, monster)
    game.zones.monster_slots.remove_top(1)
    game.state.get_player(controller).souls.append(monster.card_ref)
    engine = game.ability_engine
    waiting = execution.advance(
        entry,
        lambda frame, *_: WaitForDecision(
            engine.resolution_decision(
                ChosenSoulSelector(stage=BindingStage.RESOLUTION),
                frame.context,
                game,
                stack_id=entry,
                selected_targets=(PlayerTarget(controller),),
            ),
        ),
    )
    decision = waiting.waiting.decision
    (target,) = decision.candidates
    # Same physical soul returning to the same player has a different incarnation.
    game.retire_play_card(target.card_ref, "soul")
    replacement = game.register_play_card(
        "soul", SoulTarget(controller, target.card_ref)
    )
    assert replacement.zone_entry_id != target.zone_entry_id
    with pytest.raises(TargetResolutionError, match="no longer legal"):
        engine.validate_decision_response(
            decision,
            ChooseTarget(decision.decision_id, target),
            controller,
            game,
        )
    assert execution.frame(entry) is waiting
    game.assert_card_conservation()


@pytest.mark.parametrize("empty", [False, True])
def test_decline_and_no_eligible_targets_are_distinct(empty):
    game, execution, entry = setup_execution("choose")
    controller, delegate = game.state.turn_order
    engine = game.ability_engine
    stage = BindingStage.RESOLUTION

    def run(frame, key, response):
        if response is not None:
            return Complete(response.outcome)
        selector = (
            ChosenSoulSelector(stage=stage)
            if empty
            else ChosenPlayerSelector(
                stage=stage,
                optional=True,
            )
        )
        return WaitForDecision(
            engine.resolution_decision(
                selector,
                frame.context,
                game,
                stack_id=entry,
                selected_targets=(PlayerTarget(delegate),),
            )
        )

    waiting = execution.advance(entry, run)
    decision = waiting.waiting.decision
    command = DeclineDecision(decision.decision_id)
    if empty:
        assert decision.candidates == ()
        with pytest.raises(TargetResolutionError):
            engine.validate_decision_response(decision, command, delegate, game)
        result = DecisionResult(
            decision.decision_id, delegate, DecisionOutcome.NO_ELIGIBLE_TARGET
        )
    else:
        result = engine.validate_decision_response(decision, command, controller, game)
        assert result.outcome is DecisionOutcome.DECLINED
    execution.receive_decision(entry, result)
    done = execution.advance(entry, run)
    assert done.outcome == Complete(result.outcome)


@pytest.mark.parametrize(
    "leaf_outcome", [Complete(4), Stop(StopReason.INVALID), Stop(StopReason.CANCELLED)]
)
def test_nested_child_and_decision_priority_restoration(leaf_outcome):
    game, execution, entry = setup_execution("call-child", "use-value")
    root = execution.frame(entry)
    calls = []
    child = child_entry(game)

    def run_root(frame, key, response):
        calls.append(key)
        if key == "use-value":
            return frame.completed[0]
        if response is None:
            return WaitForChild(child.stack_id, opens_priority=True)
        assert response == ChildResult(child.stack_id, entry, Complete("handled"))
        return Complete("handled")

    waiting = execution.advance(entry, run_root)
    assert waiting.status is ExecutionStatus.WAITING_CHILD
    with pytest.raises(ContinuationError):
        execution.receive_child(entry, child.stack_id)
    assert execution.frame(entry) is waiting
    # The referee applies the child's timing policy. The coordinator never resets priority.
    game.priority.pass_priority()
    child_frame = execution.start_child(
        entry, child, ("choose", "call-leaf"), game.priority.snapshot()
    )
    assert child_frame.parent_stack_id == entry
    assert child_frame.priority != root.priority
    leaf = child_entry(game)

    def run_child(frame, key, response):
        if key == "choose":
            if response is None:
                decision = game.ability_engine.resolution_decision(
                    ChosenPlayerSelector(stage=BindingStage.RESOLUTION),
                    frame.context,
                    game,
                    stack_id=child.stack_id,
                )
                return WaitForDecision(decision)
            return Complete()
        if response is None:
            return WaitForChild(leaf.stack_id, opens_priority=False)
        assert response == ChildResult(leaf.stack_id, child.stack_id, leaf_outcome)
        return Complete("handled")

    choice = execution.advance(child.stack_id, run_child).waiting.decision
    result = game.ability_engine.validate_decision_response(
        choice,
        ChooseTarget(choice.decision_id, choice.candidates[0]),
        choice.owner_id,
        game,
    )
    with pytest.raises(ContinuationError):
        execution.receive_decision(entry, result)
    execution.receive_decision(child.stack_id, result)
    execution.advance(child.stack_id, run_child)
    with pytest.raises(ContinuationError):
        execution.start_child(entry, leaf, ("leaf",), game.priority.snapshot())
    execution.start_child(child.stack_id, leaf, ("leaf",), game.priority.snapshot())
    with pytest.raises(ContinuationError):
        execution.receive_child(child.stack_id, leaf.stack_id)
    assert (
        execution.advance(leaf.stack_id, lambda *_: leaf_outcome).outcome
        == leaf_outcome
    )
    with pytest.raises(ContinuationError):
        execution.receive_child(entry, leaf.stack_id)
    execution.receive_child(child.stack_id, leaf.stack_id)
    with pytest.raises(ContinuationError):
        execution.receive_child(child.stack_id, leaf.stack_id)
    execution.advance(child.stack_id, run_child)
    game.priority.restore(root.priority)
    execution.receive_child(entry, child.stack_id)
    with pytest.raises(ContinuationError):
        execution.receive_child(entry, child.stack_id)
    assert execution.advance(entry, run_root).outcome == Complete("handled")
    assert calls == ["call-child", "call-child", "use-value"]
    assert game.priority.snapshot() == root.priority


def test_source_reentry_keeps_provenance_but_does_not_satisfy_live_source():
    game, execution, entry = setup_execution("source-independent", "needs-source")
    context = execution.frame(entry).context
    monster = game.zones.monster_slots.get(0)
    unregister_monster_abilities(game, monster)
    game.zones.monster_slots.remove_top(0)
    place_monster_card(game, 0, monster.card_ref)
    assert game.monster_target(0).zone_entry_id != context.source.zone_entry_id

    def run(frame, key, _response):
        if key == "source-independent":
            return Complete(key)
        with pytest.raises(TargetResolutionError, match="no longer active"):
            TargetResolver(game.zone_identities).resolve(
                SourceSelector(), frame.context, game
            )
        return Stop(StopReason.INVALID)

    done = execution.advance(entry, run)
    assert done.completed == (Complete("source-independent"),)
    assert done.status is ExecutionStatus.FAILED and done.outcome == Stop(
        StopReason.INVALID
    )
    assert done.context is context
    assert done.context.source.card_ref == monster.card_ref
    assert done.context.source.zone_entry_id == context.source.zone_entry_id


def test_no_progress_fails_closed_without_repeating_partial_writes():
    game, execution, entry = setup_execution("first", "bad", "never")

    def run(_frame, key, _response):
        assert len(game.state.debug_markers) < 2
        AppendMarkerEffect(key).apply(game.state)
        return Complete() if key == "first" else None

    with pytest.raises(ContinuationError, match="no valid progress"):
        execution.advance(entry, run)
    failed = execution.frame(entry)
    assert failed.status is ExecutionStatus.FAILED and failed.cursor == 1
    assert failed.completed == (Complete(),)
    with pytest.raises(ContinuationError):
        execution.advance(entry, run)
    assert game.state.debug_markers == ["first", "bad"]


def test_same_instruction_cannot_wait_again_on_consumed_decision():
    game, execution, entry = setup_execution("choose")
    engine = game.ability_engine
    selector = ChosenPlayerSelector(stage=BindingStage.RESOLUTION)
    first = execution.advance(
        entry,
        lambda frame, *_: WaitForDecision(
            engine.resolution_decision(selector, frame.context, game, stack_id=entry),
        ),
    ).waiting
    decision = first.decision
    result = engine.validate_decision_response(
        decision,
        ChooseTarget(decision.decision_id, decision.candidates[0]),
        decision.owner_id,
        game,
    )
    execution.receive_decision(entry, result)

    def repeat(frame, key, response):
        assert frame.cursor == 0 and response is result
        return first

    with pytest.raises(ContinuationError, match="reused"):
        execution.advance(entry, repeat)
    failed = execution.frame(entry)
    assert failed.status is ExecutionStatus.FAILED
    assert failed.cursor == 0 and failed.completed == ()
