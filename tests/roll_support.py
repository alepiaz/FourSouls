"""Public-command helpers for tests that do not respond to the die."""

from foursouls.engine.game_loop import StepResult
from foursouls.model.commands import PassPriority, RollCombat
from foursouls.model.stack_metadata import StackKind


def pass_die(game):
    assert game.stack.top().metadata.kind is StackKind.DIE_ROLL
    events = []
    for _ in game.state.turn_order:
        events.extend(game.step(PassPriority(), actor=game.acting_seat).events)
    return StepResult(events=tuple(events))


def roll_and_pass(game):
    placed = game.step(RollCombat(), actor=game.acting_seat)
    resolved = pass_die(game)
    return StepResult(events=placed.events + resolved.events)
