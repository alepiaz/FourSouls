"""Map one printed stack entry to the shared continuation driver."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from foursouls.cards.names import pretty_name
from foursouls.engine.continuation import (
    Complete,
    Continuation,
    ExecutionFrame,
    InstructionOutcome,
    InstructionRunner,
    InterruptionResult,
    Stop,
    StopReason,
    WaitForDecision,
)
from foursouls.engine.events import CardDiscarded
from foursouls.engine.target_resolver import TargetResolver
from foursouls.model.abilities import (
    AllMonstersSelector,
    ChoiceSelector,
    DiscardLootFromHandDefinition,
    DrawControllerLootDefinition,
    EffectDefinition,
    HandOperationDefinition,
    PileOperationEffect,
    VoteToDestroyItemDefinition,
)
from foursouls.model.decisions import BindingStage, DecisionOutcome, DecisionResult
from foursouls.model.effects import Effect
from foursouls.model.game_state import GameState
from foursouls.model.target import (
    AnyTarget,
    HandCardTarget,
    ItemVoteTarget,
    PileCardTarget,
    PlayerTarget,
    ReplacementOrderTarget,
    TriggerOrderTarget,
)

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.engine.stack import StackItem


@runtime_checkable
class InteractiveInstruction(Protocol):
    """An instruction that may ask for decisions before it takes effect."""

    def validate(self, ctx: GameState) -> bool: ...

    def run_instruction(
        self, frame: ExecutionFrame, key: str, response: InterruptionResult | None
    ) -> InstructionOutcome: ...


@dataclass(frozen=True, slots=True)
class PreparedInstruction:
    """Compatibility adapter for effects produced by existing card factories."""

    type: str
    effect: Effect | InteractiveInstruction
    invalid_is_noop: bool = False
    requires_previous_success: bool = False


@dataclass(frozen=True, slots=True)
class ResolutionChoice:
    selector: ChoiceSelector

    @property
    def type(self) -> str:
        return self.selector.type


@dataclass(frozen=True, slots=True)
class ResolutionGroup:
    selector: AllMonstersSelector

    @property
    def type(self) -> str:
        return self.selector.type


def apply_printed_instruction(
    effect: Effect | InteractiveInstruction, frame: ExecutionFrame, game: Game
) -> InstructionOutcome:
    from foursouls.engine.replacement import (
        ReplaceableResource,
        ResourceBatch,
        begin_resource_replacement,
        resource_batch_runner,
        resource_replacement_runner,
    )

    if isinstance(effect, InteractiveInstruction):
        return effect.run_instruction(frame, frame.instructions[frame.cursor], None)
    if isinstance(effect, ResourceBatch):
        return resource_batch_runner(effect, game)(
            frame, frame.instructions[frame.cursor], None
        )
    if isinstance(effect, ReplaceableResource):
        ordered = begin_resource_replacement(effect, game)
        if ordered is not None:
            progress, owner = ordered
            return resource_replacement_runner(effect, progress, owner, game)(
                frame, frame.instructions[frame.cursor], None
            )
    return Complete(effect.apply(game.state) is not False)


@dataclass(frozen=True, slots=True)
class PrintedSequence:
    definitions: tuple[
        EffectDefinition | PreparedInstruction | ResolutionChoice | ResolutionGroup, ...
    ]

    @property
    def instruction_keys(self) -> tuple[str, ...]:
        return tuple(definition.type for definition in self.definitions)

    def start(self, item: StackItem, game: Game) -> Continuation:
        if item.effect is not self:
            raise ValueError("sequence does not belong to this stack entry")
        return Continuation(
            item,
            self.instruction_keys,
            game.priority.snapshot(),
        )

    def advance(
        self,
        execution: Continuation,
        stack_id: int,
        game: Game,
        *,
        run: InstructionRunner | None = None,
    ) -> ExecutionFrame:
        """Drive the captured sequence with the registry or a rules instruction adapter."""

        def dispatch(
            frame: ExecutionFrame, key: str, response: InterruptionResult | None
        ):
            if frame.cursor == 0 and response is None:
                # Explicit pre-stack choices are targets of the whole ability. Captured
                # roles and source references are checked by the instructions that use them.
                resolver = TargetResolver(game.zone_identities)
                for result in frame.context.decision_results:
                    if result.outcome is DecisionOutcome.SELECTED and (
                        result.target is None
                        or isinstance(
                            result.target,
                            (
                                HandCardTarget,
                                ItemVoteTarget,
                                PileCardTarget,
                                TriggerOrderTarget,
                                ReplacementOrderTarget,
                            ),
                        )
                        or not resolver.is_eligible(result.target, game)
                    ):
                        return Stop(StopReason.INVALID)
            if run is not None:
                return run(frame, key, response)
            definition = self.definitions[frame.cursor]
            if any(
                isinstance(self.definitions[index], ResolutionChoice)
                and result.value is False
                for index, result in enumerate(frame.completed)
            ):
                return Complete(False)
            if isinstance(definition, PileOperationEffect):
                from foursouls.engine.pile_operations import resolve_pile_operation

                return resolve_pile_operation(definition, frame, response, game)
            targets = (
                *frame.context.selected_targets,
                *(
                    target
                    for result in frame.completed
                    for target in result.bound_targets
                ),
            )
            if isinstance(definition, DiscardLootFromHandDefinition):
                return _discard_loot_from_hand(
                    definition, frame, targets, response, stack_id, game
                )
            if isinstance(definition, VoteToDestroyItemDefinition):
                from foursouls.engine.item_voting import resolve_item_vote

                return resolve_item_vote(frame, response, game)
            if isinstance(definition, HandOperationDefinition):
                from foursouls.engine.hand_operations import resolve_hand_operation

                return resolve_hand_operation(
                    definition, frame, targets, response, game
                )
            if isinstance(definition, ResolutionGroup):
                context = replace(frame.context, selected_targets=targets)
                resolution = TargetResolver(game.zone_identities).resolve(
                    definition.selector, context, game, stage=BindingStage.RESOLUTION
                )
                return Complete(bound_targets=resolution.selected)
            if isinstance(definition, ResolutionChoice):
                if isinstance(response, DecisionResult):
                    selected = response.target
                    if (
                        response.outcome is DecisionOutcome.SELECTED
                        and selected is not None
                        and not isinstance(
                            selected,
                            (
                                HandCardTarget,
                                ItemVoteTarget,
                                PileCardTarget,
                                TriggerOrderTarget,
                                ReplacementOrderTarget,
                            ),
                        )
                    ):
                        return Complete(True, bound_targets=(selected,))
                    return Complete(False)
                return WaitForDecision(
                    game.ability_engine.resolution_decision(
                        definition.selector,
                        frame.context,
                        game,
                        stack_id=stack_id,
                        selected_targets=targets,
                    )
                )
            if response is not None:
                raise ValueError(
                    "resuming an interruption requires its instruction adapter"
                )
            if isinstance(definition, PreparedInstruction):
                if definition.requires_previous_success and (
                    not frame.completed or frame.completed[-1].value is not True
                ):
                    return Complete(False)
                effect = definition.effect
            else:
                context = replace(
                    frame.context, selected_targets=targets, execution_stack_id=stack_id
                )
                effect = game.ability_engine.effect_registry.build(
                    definition, context, game
                )
            if not effect.validate(game.state):
                if isinstance(definition, DrawControllerLootDefinition):
                    return Complete(False)
                if (
                    isinstance(definition, PreparedInstruction)
                    and definition.invalid_is_noop
                ):
                    return Complete(False)
                return Stop(StopReason.INVALID)
            return apply_printed_instruction(effect, frame, game)

        return execution.advance(stack_id, dispatch)


def _discard_loot_from_hand(
    definition: DiscardLootFromHandDefinition,
    frame: ExecutionFrame,
    targets: tuple[AnyTarget, ...],
    response: InterruptionResult | None,
    stack_id: int,
    game: Game,
) -> Complete | Stop | WaitForDecision:
    index = definition.player_target_index
    player = targets[index] if index < len(targets) else None
    if not isinstance(player, PlayerTarget) or game.zones is None:
        return Stop(StopReason.INVALID)
    if response is None:
        return WaitForDecision(
            game.ability_engine.hand_discard_decision(
                frame.context, player.player_id, stack_id, game
            )
        )
    if not isinstance(response, DecisionResult) or not isinstance(
        response.target, HandCardTarget
    ):
        return Complete(False)
    card = response.target.card_ref
    hand = game.state.get_player(player.player_id).hand
    hand.remove(card)
    game.zones.loot_discard.add(card)
    game.emit(
        CardDiscarded(
            player.player_id, card.card_id, pretty_name(card.card_id), "loot_discard"
        )
    )
    return Complete(True)
