from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from foursouls.engine.condition_evaluator import (
    ConditionEvaluationState,
    ConditionEvaluator,
)
from foursouls.engine.effect_registry import EffectRegistry
from foursouls.engine.events import DecisionCompleted, Event
from foursouls.engine.target_resolver import (
    TargetResolutionError,
    TargetResolver,
)
from foursouls.model.abilities import (
    AbilityContext,
    AbilityInstance,
    AbilityKind,
    ChoiceSelector,
)
from foursouls.model.refs import PlayerId
from foursouls.model.commands import ChooseTarget, DeclineDecision
from foursouls.model.decisions import (
    BindingStage, DecisionKind, DecisionOutcome, DecisionResult, PendingDecision,
)
from foursouls.model.target import AnyTarget
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game


@dataclass(slots=True)
class PendingTrigger:
    pending_id: int
    ability: AbilityInstance
    context: AbilityContext
    next_selector_index: int = 0
    choice: PendingDecision | None = None


@dataclass(slots=True)
class TriggerQueue:
    _items: deque[PendingTrigger] = field(default_factory=deque)
    _next_pending_id: int = 1

    def enqueue(
        self,
        ability: AbilityInstance,
        context: AbilityContext,
    ) -> PendingTrigger:
        pending = PendingTrigger(
            pending_id=self._next_pending_id,
            ability=ability,
            context=context,
        )
        self._next_pending_id += 1
        self._items.append(pending)
        return pending

    def peek(self) -> PendingTrigger | None:
        return self._items[0] if self._items else None

    def pop(self) -> PendingTrigger:
        if not self._items:
            raise IndexError("trigger queue is empty")
        return self._items.popleft()

    def __len__(self) -> int:
        return len(self._items)


@dataclass(slots=True)
class AbilityEngine:
    condition_evaluator: ConditionEvaluator = field(
        default_factory=ConditionEvaluator
    )
    effect_registry: EffectRegistry = field(default_factory=EffectRegistry)
    trigger_queue: TriggerQueue = field(default_factory=TriggerQueue)

    _next_decision_id: int = 1

    def observe(
        self,
        event: Event,
        game: "Game",
    ) -> tuple[AbilityContext, ...]:
        subscriptions = game.event_dispatcher.subscriptions_for(type(event))
        contexts = game.capture_event_contexts(event)
        enqueued = []

        condition_state = ConditionEvaluationState(
            active_zone_entry_ids=game.zone_identities.active_zone_entry_ids
        )
        for subscription, context in zip(
            subscriptions,
            contexts,
            strict=True,
        ):
            ability = subscription.ability
            # Replacement abilities are resolved synchronously by the
            # replacement pipeline before the event reaches the normal queue.
            if ability.definition.kind is AbilityKind.REPLACEMENT:
                continue
            if not ability.can_use(game.state.turn_number):
                continue
            if not self.condition_evaluator.matches(
                ability,
                context,
                condition_state,
            ):
                continue

            self.trigger_queue.enqueue(ability, context)
            enqueued.append(context)

        return tuple(enqueued)

    def prepare_next(self, game: "Game", *, allow_choice: bool = True) -> PendingTrigger | None:
        """Bind at placement, retiring executions that cannot be placed."""
        while (pending := self.trigger_queue.peek()) is not None:
            if (
                pending.ability.can_use(game.state.turn_number)
                and self._advance_targets(pending, game, allow_choice=allow_choice)
            ):
                return pending
            self.trigger_queue.pop()
        return None

    def decision_commands(
        self, decision: PendingDecision, game: "Game",
    ) -> list[ChooseTarget | DeclineDecision]:
        resolver = TargetResolver(game.zone_identities)
        commands: list[ChooseTarget | DeclineDecision] = [
            ChooseTarget(decision.decision_id, target)
            for target in decision.candidates
            if resolver.is_eligible(target, game)
        ]
        if decision.optional:
            commands.append(DeclineDecision(decision.decision_id))
        return commands

    def answer(
        self, command: ChooseTarget | DeclineDecision, actor: PlayerId, game: "Game",
    ) -> None:
        pending = self.trigger_queue.peek()
        decision = pending.choice if pending is not None else None
        if (decision is None or decision.decision_id != command.decision_id
                or decision.stage is not BindingStage.PRE_STACK):
            raise TargetResolutionError("decision is no longer pending")
        if actor != decision.owner_id:
            raise TargetResolutionError("wrong player attempted target choice")
        if command not in self.decision_commands(decision, game):
            raise TargetResolutionError("decision response is no longer legal")

        game.log.clear()

        if isinstance(command, DeclineDecision):
            self._complete(pending, decision, DecisionOutcome.DECLINED, game)
            self.trigger_queue.pop()
            return

        self._complete(pending, decision, DecisionOutcome.SELECTED, game, command.target)
        pending.context = replace(
            pending.context,
            selected_targets=pending.context.selected_targets + (command.target,),
        )
        pending.next_selector_index += 1

    def resolve_next(self, game: "Game", *, allow_choice: bool = True) -> PendingTrigger | None:
        pending = self.prepare_next(game, allow_choice=allow_choice)
        if pending is None or pending.next_selector_index < len(pending.ability.definition.targets):
            return None

        effects = self.effect_registry.build_sequence(
            pending.ability.definition.effects,
            pending.context,
            game,
        )
        self.trigger_queue.pop()
        pending.ability.record_use(game.state.turn_number)

        context = pending.context
        metadata = StackMetadata(
            StackKind.TRIGGERED_ABILITY,
            StackSourceKind.MONSTER if context.source.zone == "monster_slot"
            else StackSourceKind(context.source.zone),
            context.source.card_ref,
            zone_entry_id=context.source.zone_entry_id,
            ability_id=context.ability_id,
            ability_instance_id=context.ability_instance_id,
        )
        for index, effect in reversed(tuple(enumerate(effects))):
            game.push_to_stack(
                controller_id=context.controller_id,
                metadata=metadata,
                effect=effect,
                context=context,
                label=(
                    f"Ability:{pending.ability.definition.ability_id}:{index}"
                ),
            )
        return pending

    @staticmethod
    def _complete(
        pending: PendingTrigger, decision: PendingDecision, outcome: DecisionOutcome,
        game: "Game", target: AnyTarget | None = None,
    ) -> None:
        result = DecisionResult(decision.decision_id, decision.owner_id, outcome, target)
        pending.context = replace(
            decision.context,
            decision_results=decision.context.decision_results + (result,),
        )
        pending.choice = None
        game.log.append(DecisionCompleted(result))

    def _advance_targets(self, pending: PendingTrigger, game: "Game", *, allow_choice: bool) -> bool:
        if pending.choice is not None:
            return True
        resolver = TargetResolver(game.zone_identities)
        selectors = pending.ability.definition.targets
        while pending.next_selector_index < len(selectors):
            selector = selectors[pending.next_selector_index]
            if isinstance(selector, ChoiceSelector) and not allow_choice:
                return True
            resolution = resolver.resolve(selector, pending.context, game)
            if resolution.requires_choice:
                assert isinstance(selector, ChoiceSelector)
                decision = PendingDecision(
                    decision_id=self._next_decision_id,
                    owner_id=resolution.chooser_id,
                    kind=DecisionKind.TARGET,
                    stage=BindingStage.PRE_STACK,
                    candidates=resolution.candidates,
                    optional=selector.optional,
                    context=replace(pending.context, decision_owner_id=resolution.chooser_id),
                    trigger_id=pending.pending_id,
                )
                self._next_decision_id += 1
                if not decision.candidates:
                    self._complete(pending, decision, DecisionOutcome.NO_ELIGIBLE_TARGET, game)
                    return False
                pending.choice = decision
                return True
            pending.context = replace(
                pending.context,
                selected_targets=pending.context.selected_targets + resolution.selected,
            )
            pending.next_selector_index += 1
        return True
