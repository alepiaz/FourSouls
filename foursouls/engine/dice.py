"""One D6 provider for attack rolls and printed roll instructions."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from foursouls.engine.continuation import (
    ChildResult,
    Complete,
    Stop,
    StopReason,
    WaitForChild,
    WaitForDecision,
)
from foursouls.engine.controlled_effects import roll_modifier
from foursouls.engine.events import (
    RollCancelled,
    RollFinalized,
    RollModified,
    RollPlaced,
)
from foursouls.engine.printed_sequence import (
    InteractiveInstruction,
    PrintedSequence,
    apply_printed_instruction,
)
from foursouls.model.combat_state import CombatState
from foursouls.model.decisions import DecisionResult
from foursouls.model.effects import Effect
from foursouls.model.rolls import (
    PendingRoll,
    RollCategory,
    RollChange,
    RollOperation,
    RollStatus,
    RollView,
)
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.model.target import RollTarget

if TYPE_CHECKING:
    from foursouls.engine.continuation import ExecutionFrame
    from foursouls.engine.game_loop import Game
    from foursouls.model.abilities import AbilityContext
    from foursouls.model.refs import PlayerId


def attack_roll_is_live(game: Game, combat: CombatState) -> bool:
    if game.combat is not combat or not combat.is_active or game.zones is None:
        return False
    monster = game.zones.monster_slots.get(combat.defender_slot)
    return (
        monster is not None
        and monster.card_ref == combat.monster_ref
        and monster.zone_entry_id == combat.defender_entry_id
        and monster.is_alive()
        and game.state.get_player(combat.attacker_id).is_alive()
    )


@dataclass(frozen=True, slots=True)
class DiceSequence(PrintedSequence):
    roll: PendingRoll
    combat: CombatState | None = None

    @property
    def instruction_keys(self):
        return ("finalize_roll",)

    def is_live(self, game: Game) -> bool:
        if self.roll.status is not RollStatus.PENDING:
            return False
        return self.combat is None or attack_roll_is_live(game, self.combat)

    def cancel(self, game: Game, reason: str) -> None:
        if self.roll.status is RollStatus.PENDING:
            self.roll.status = RollStatus.CANCELLED
            game.log.append(RollCancelled(self.roll.stack_id, reason))

    def advance(self, execution, stack_id, game):
        def finalize(frame, key, response):
            roll = self.roll
            if roll.status is not RollStatus.PENDING:
                return Stop(StopReason.CANCELLED)
            if not self.is_live(game):
                self.cancel(game, "attack_no_longer_live")
                return Stop(StopReason.CANCELLED)
            # Apply continuous modifiers after responses and before final-roll triggers.
            roll.status = RollStatus.PRE_FINAL
            roll.status = RollStatus.CONTINUOUS
            roll.final_value = counted_value(game, roll)
            roll.status = RollStatus.FINAL
            game.emit(
                RollFinalized(
                    stack_id,
                    roll.roller,
                    roll.controller,
                    roll.category,
                    roll.final_value,
                    cause_stack_id=roll.cause_stack_id,
                    source_ref=frame.metadata.source_ref,
                )
            )
            if self.combat is not None:
                from foursouls.rulesets.common.combat import apply_combat_roll

                apply_combat_roll(game, self.combat, roll.final_value)
            return Complete(roll.final_value)

        return execution.advance(stack_id, finalize)


def counted_value(game: Game, roll: PendingRoll | RollView) -> int:
    """Return what a die counts as with the bonuses of the player who rolled it."""
    player = game.state.get_player(roll.roller)
    return max(1, min(6, roll.value + roll_modifier(player, roll.category)))


def place_roll(
    game: Game,
    context: AbilityContext,
    *,
    roller: PlayerId,
    category: RollCategory,
    cause_stack_id: int | None = None,
    combat: CombatState | None = None,
) -> PendingRoll:
    roll = PendingRoll(roller, roller, category, game.rng.roll_d6(), cause_stack_id)
    source = context.source
    if combat is not None:
        metadata = StackMetadata(StackKind.DIE_ROLL, StackSourceKind.RULES)
    else:
        source_kind = StackSourceKind.for_zone(source.zone)
        metadata = StackMetadata(
            StackKind.DIE_ROLL,
            source_kind,
            source.card_ref,
            zone_entry_id=source.zone_entry_id if source.zone != "loot" else None,
        )
    item = game.push_to_stack(
        controller_id=roller,
        context=context,
        metadata=metadata,
        effect=DiceSequence((), roll, combat),
        label=f"Roll:{category.value}",
    )
    roll.stack_id = item.stack_id
    game.log.append(RollPlaced(item.stack_id, roller, category, roll.value))
    return roll


def pending_dice(game: Game):
    return tuple(
        item.effect
        for item in game.stack.items()
        if isinstance(item.effect, DiceSequence) and item.effect.is_live(game)
    )


def pending_roll(game: Game, stack_id: int) -> PendingRoll | None:
    return next(
        (die.roll for die in pending_dice(game) if die.roll.stack_id == stack_id), None
    )


def changed_value(before: int, operation: RollOperation, value: int | None) -> int:
    """Return the face of a die after a change that needs no new roll."""
    match operation:
        case RollOperation.FLIP:
            return 7 - before
        case RollOperation.SET:
            if type(value) is not int or not 1 <= value <= 6:
                raise ValueError("set requires a D6 face")
            return value
        case RollOperation.ADD:
            if type(value) is not int:
                raise ValueError("add requires an integer")
            return max(1, min(6, before + value))
        case _:
            raise ValueError("unknown roll operation")


def modify_roll(
    game: Game,
    stack_id: int,
    operation: RollOperation,
    actor: PlayerId,
    value: int | None = None,
) -> bool:
    roll = pending_roll(game, stack_id)
    if roll is None:
        return False
    before = roll.value
    if operation is RollOperation.REROLL:
        value = game.rng.roll_d6()
    else:
        value = changed_value(before, operation, value)
    roll.value = value
    roll.changes.append(RollChange(operation, before, value, actor))
    game.log.append(RollModified(stack_id, actor, operation, before, value))
    if operation is RollOperation.REROLL:
        game.roll_priority = roll.controller
    return True


@dataclass(frozen=True, slots=True)
class RollBranches(PrintedSequence):
    branches: Mapping[int, Effect | InteractiveInstruction]

    @property
    def instruction_keys(self):
        return ("roll_branch",)

    def rolled(self, frame: ExecutionFrame) -> Effect | InteractiveInstruction | None:
        """Return what the final face does, once the die of ``frame`` has resolved."""
        for entry in frame.received:
            match entry.result:
                case ChildResult(outcome=Complete(value=int(face))):
                    return self.branches.get(face)
        return None

    def advance(self, execution, stack_id, game):
        def run(frame, key, response):
            if response is None:
                roll = place_roll(
                    game,
                    frame.context,
                    roller=frame.context.controller_id,
                    category=RollCategory.NON_ATTACK,
                    cause_stack_id=stack_id,
                )
                return WaitForChild(roll.stack_id, opens_priority=True)
            if not isinstance(response, ChildResult) or not isinstance(
                response.outcome, Complete
            ):
                return Complete(False)
            branch = self.rolled(frame)
            if branch is not None and branch.validate(game.state):
                return apply_printed_instruction(branch, frame, game)
            return Complete(True)

        return PrintedSequence.advance(self, execution, stack_id, game, run=run)


@dataclass(frozen=True, slots=True)
class RollControl(PrintedSequence):
    target: RollTarget
    operation: RollOperation
    options: tuple[int, ...] = ()
    category: RollCategory | None = None

    @property
    def instruction_keys(self):
        return ("control_roll",)

    def advance(self, execution, stack_id, game):
        def run(frame, key, response):
            roll = pending_roll(game, self.target.stack_id)
            if roll is None or (
                self.category is not None and roll.category is not self.category
            ):
                return Stop(StopReason.INVALID)
            if self.options and response is None:
                return WaitForDecision(
                    game.ability_engine.roll_value_decision(
                        frame.context,
                        stack_id=stack_id,
                        candidates=tuple(
                            RollTarget(roll.stack_id, value) for value in self.options
                        ),
                    )
                )
            value = None
            if isinstance(response, DecisionResult):
                if not isinstance(response.target, RollTarget):
                    return Stop(StopReason.INVALID)
                value = response.target.value
            modify_roll(
                game, roll.stack_id, self.operation, frame.context.controller_id, value
            )
            return Complete(True)

        return PrintedSequence.advance(self, execution, stack_id, game, run=run)
