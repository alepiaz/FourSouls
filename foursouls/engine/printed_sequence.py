"""Map one printed stack entry to the shared continuation driver."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from foursouls.engine.continuation import (
    Complete, Continuation, ExecutionFrame, InstructionRunner, InterruptionResult, Stop, StopReason,
)
from foursouls.engine.target_resolver import TargetResolver
from foursouls.model.abilities import EffectDefinition
from foursouls.model.decisions import DecisionOutcome
from foursouls.model.effects import Effect

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.engine.stack import StackItem


@dataclass(frozen=True, slots=True)
class PreparedInstruction:
    """Compatibility adapter for effects produced by existing card factories."""

    type: str
    effect: Effect
    invalid_is_noop: bool = False
    requires_previous_success: bool = False


@dataclass(frozen=True, slots=True)
class PrintedSequence:
    definitions: tuple[EffectDefinition | PreparedInstruction, ...]

    def start(self, item: StackItem, game: Game) -> Continuation:
        if item.effect is not self:
            raise ValueError("sequence does not belong to this stack entry")
        return Continuation(
            item, tuple(definition.type for definition in self.definitions), game.priority.snapshot(),
        )

    def advance(
        self, execution: Continuation, stack_id: int, game: Game,
        *, run: InstructionRunner | None = None,
    ) -> ExecutionFrame:
        """Drive the captured sequence with the registry or a rules instruction adapter."""
        def dispatch(frame: ExecutionFrame, key: str, response: InterruptionResult | None):
            if frame.cursor == 0 and response is None:
                # Explicit pre-stack choices are targets of the whole ability. Captured
                # roles and source references are checked by the instructions that use them.
                resolver = TargetResolver(game.zone_identities)
                for result in frame.context.decision_results:
                    if result.outcome is DecisionOutcome.SELECTED and (
                        result.target is None or not resolver.is_eligible(result.target, game)
                    ):
                        return Stop(StopReason.INVALID)
            if run is not None:
                return run(frame, key, response)
            if response is not None:
                raise ValueError("resuming an interruption requires its instruction adapter")
            definition = self.definitions[frame.cursor]
            if isinstance(definition, PreparedInstruction):
                if definition.requires_previous_success and (
                    not frame.completed or frame.completed[-1].value is not True
                ):
                    return Complete(False)
                effect = definition.effect
            else:
                effect = game.ability_engine.effect_registry.build(definition, frame.context, game)
            if not effect.validate(game.state):
                if isinstance(definition, PreparedInstruction) and definition.invalid_is_noop:
                    return Complete(False)
                return Stop(StopReason.INVALID)
            effect.apply(game.state)
            return Complete(True)

        return execution.advance(stack_id, dispatch)
