"""Public-command helpers for turn and combat windows."""

from foursouls.engine.game_loop import StepResult
from foursouls.model.commands import (
    DeclareAttack,
    DeclarePurchase,
    DeclineDecision,
    EndTurn,
    PassPriority,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.phase import Phase
from foursouls.model.stack_metadata import StackKind


def pass_cycle(game, submit=None):
    if submit is None:

        def submit(command):
            return game.step(command, actor=game.acting_seat)

    events = []
    for _ in game.state.turn_order:
        events.extend(submit(PassPriority()).events)
    return StepResult(events=tuple(events))


def choose_event_order(game, first="additional_attack", submit=None):
    decision = game.pending_decision
    assert decision.kind is DecisionKind.TRIGGER_ORDER
    command = next(
        action.command
        for action in game.get_legal_actions(actor=decision.owner_id)
        if game.ability_engine.trigger_queue.get(
            action.command.target
        ).context.ability_id
        == first
    )
    if submit is not None:
        return submit(command)
    return game.step(command, actor=decision.owner_id)


def decline_pile_choice(game, submit=None):
    decision = game.pending_decision
    command = next(
        action.command
        for action in game.get_legal_actions(actor=decision.owner_id)
        if isinstance(action.command, DeclineDecision)
    )
    if submit is not None:
        return submit(command)
    return game.step(command, actor=decision.owner_id)


def reach_action(game):
    for _ in range(20):
        if game.state.phase is Phase.ACTION:
            return
        pass_cycle(game)
    raise AssertionError("did not reach the action phase")


def discard_to_limit(game):
    """Give up the first card of the hand while the end phase asks for one."""
    events = []
    while (
        decision := game.pending_decision
    ) is not None and decision.kind is DecisionKind.HAND_LIMIT:
        command = game.legal_commands(actor=decision.owner_id)[0]
        events.extend(game.step(command, actor=decision.owner_id).events)
    return events


def complete_turn(game):
    """End the turn, with the first cards of the hand as hand-limit discards."""
    events = []
    if game.state.phase is Phase.ACTION:
        events.extend(game.step(EndTurn(), actor=game.acting_seat).events)
        events.extend(pass_cycle(game).events)
    for _ in range(20):
        if game.state.phase is Phase.START:
            return StepResult(events=tuple(events))
        events.extend(pass_cycle(game).events)
        if game.state.phase is Phase.END:
            events.extend(discard_to_limit(game))
    raise AssertionError("did not complete the end phase")


def declare_attack(game, submit=None):
    if submit is None:

        def submit(command):
            return game.step(command, actor=game.acting_seat)

    submit(DeclareAttack())
    pass_cycle(game, submit)


def choose_attack(game, command, *, actor=None, submit=None):
    if not game.attack_target_pending:
        declare_attack(game, submit)
    if submit is not None:
        return submit(command)
    return game.step(command, actor=actor or game.acting_seat)


def declare_purchase(game, submit=None):
    if submit is None:

        def submit(command):
            return game.step(command, actor=game.acting_seat)

    submit(DeclarePurchase())
    pass_cycle(game, submit)


def choose_purchase(game, command, *, actor=None, submit=None):
    """Declare a purchase if none waits for its choice, then choose."""
    if not game.purchase_choice_pending:
        declare_purchase(game, submit)
    if submit is not None:
        return submit(command)
    return game.step(command, actor=actor or game.acting_seat)


def place_die(game, submit=None):
    result = pass_cycle(game, submit)
    assert game.stack.top().metadata.kind is StackKind.DIE_ROLL
    return result


def pass_die(game):
    assert game.stack.top().metadata.kind is StackKind.DIE_ROLL
    return pass_cycle(game)


def roll_and_pass(game):
    placed = place_die(game)
    resolved = pass_die(game)
    hit = pass_hit_damage(game)
    return StepResult(events=placed.events + resolved.events + hit + pass_death(game))


def pass_hit_damage(game, submit=None):
    if not game.stack.empty() and game.stack.top().label == "CombatHitDamage":
        return pass_cycle(game, submit).events
    return ()


def pass_death(game):
    events = []
    for _ in range(3 * len(game.stack) + 2):
        decision = game.pending_decision
        if decision is not None and decision.kind is DecisionKind.DEATH_PENALTY:
            command = game.legal_commands(actor=decision.owner_id)[0]
            events.extend(game.step(command, actor=decision.owner_id).events)
            continue
        entry = game.stack.top()
        if entry is None or entry.metadata.kind is not StackKind.DEATH:
            break
        events.extend(pass_cycle(game).events)
    return tuple(events)
