from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
from itertools import takewhile
from typing import TYPE_CHECKING

from foursouls.engine.condition_evaluator import (
    ConditionEvaluationState,
    ConditionEvaluator,
)
from foursouls.engine.effect_registry import EffectRegistry
from foursouls.engine.events import DecisionCompleted, Event, EventEntered
from foursouls.engine.printed_sequence import (
    PrintedSequence,
    ResolutionChoice,
    ResolutionGroup,
)
from foursouls.engine.target_resolver import (
    TargetResolutionError,
    TargetResolver,
)
from foursouls.model.abilities import (
    AbilityContext,
    AbilityInstance,
    AbilityKind,
    AbilitySource,
    AllMonstersSelector,
    ChoiceSelector,
    DiscardLootFromHandDefinition,
    HandOperationDefinition,
    PileOperationEffect,
    VoteToDestroyItemDefinition,
)
from foursouls.model.commands import ChooseTarget, DeclineDecision
from foursouls.model.decisions import (
    BindingStage,
    DecisionKind,
    DecisionOutcome,
    DecisionResult,
    PendingDecision,
)
from foursouls.model.effects import Effect
from foursouls.model.refs import PlayerId
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.model.target import (
    AnyTarget,
    DecisionTarget,
    HandCardTarget,
    ItemTarget,
    ItemVoteTarget,
    PileCardTarget,
    ReplacementOrderTarget,
    RollTarget,
    TriggerOrderTarget,
)

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game


def _decision_target_is_live(
    target: DecisionTarget, game: Game, resolver: TargetResolver, kind: DecisionKind
) -> bool:
    if isinstance(target, TriggerOrderTarget):
        decision = game.ability_engine.trigger_queue.order_choice
        return decision is not None and target in decision.candidates
    if isinstance(target, PileCardTarget):
        return game.zones is not None and game.zones.matches_pile_card(target)
    if isinstance(target, HandCardTarget):
        return target.card_ref in game.state.get_player(target.player_id).hand
    if isinstance(target, ItemVoteTarget):
        from foursouls.engine.item_voting import live_vote_item

        return live_vote_item(target.item, game)
    if isinstance(target, ReplacementOrderTarget):
        decision = game.pending_decision
        return decision is not None and target in decision.candidates
    return resolver.is_eligible(
        target, game, allow_eternal_item=kind is DecisionKind.GIVE_PAYMENT_ITEM
    )


@dataclass(slots=True)
class PendingTrigger:
    pending_id: int
    ability: AbilityInstance
    context: AbilityContext
    next_selector_index: int = 0
    choice: PendingDecision | None = None
    order_group: int | None = None


@dataclass(slots=True)
class TriggerQueue:
    _items: deque[PendingTrigger] = field(default_factory=deque)
    _next_pending_id: int = 1
    order_choice: PendingDecision | None = None

    def enqueue(
        self,
        ability: AbilityInstance,
        context: AbilityContext,
        *,
        order_group: int | None = None,
    ) -> PendingTrigger:
        pending = PendingTrigger(
            pending_id=self._next_pending_id,
            ability=ability,
            context=context,
            order_group=order_group,
        )
        self._next_pending_id += 1
        self._items.append(pending)
        return pending

    def enqueue_group(
        self, group: list[tuple[AbilityInstance, AbilityContext]]
    ) -> None:
        order_group = self._next_pending_id if len(group) > 1 else None
        for ability, context in group:
            self.enqueue(ability, context, order_group=order_group)

    def ordering_candidates(
        self, pending: PendingTrigger, turn_number: int
    ) -> tuple[TriggerOrderTarget, ...]:
        if pending.order_group is None:
            return ()
        return tuple(
            TriggerOrderTarget(item.pending_id)
            for item in takewhile(
                lambda item: item.order_group == pending.order_group, self._items
            )
            if item.ability.can_use(turn_number)
        )

    def choose_next(self, target: TriggerOrderTarget) -> None:
        pending = self.get(target)
        self._items.remove(pending)
        pending.order_group = None
        self._items.appendleft(pending)
        self.order_choice = None

    def get(self, target: TriggerOrderTarget) -> PendingTrigger:
        return next(
            item for item in self._items if item.pending_id == target.pending_id
        )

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
    condition_evaluator: ConditionEvaluator = field(default_factory=ConditionEvaluator)
    effect_registry: EffectRegistry = field(default_factory=EffectRegistry)
    trigger_queue: TriggerQueue = field(default_factory=TriggerQueue)

    _next_decision_id: int = 1

    def observe(
        self,
        events: tuple[Event, ...],
        game: "Game",
    ) -> tuple[AbilityContext, ...]:
        groups: dict[PlayerId | None, list[tuple[AbilityInstance, AbilityContext]]] = {}
        enqueued = []

        for ability, context in self.triggered_by(events, game):
            controller = (
                None if context.source.zone == "monster_slot" else context.controller_id
            )
            groups.setdefault(controller, []).append((ability, context))
            enqueued.append(context)

        if not enqueued:
            return ()

        turn_order = game.state.turn_order
        active_index = turn_order.index(game.state.active_player_id)
        for controller in (
            None,
            *turn_order[active_index:],
            *turn_order[:active_index],
        ):
            self.trigger_queue.enqueue_group(groups.get(controller, []))

        return tuple(enqueued)

    def triggered_by(
        self, events: tuple[Event, ...], game: Game
    ) -> tuple[tuple[AbilityInstance, AbilityContext], ...]:
        """Return the abilities that trigger on the events, without queueing them."""
        condition_state = ConditionEvaluationState.of(game)
        return tuple(
            (ability, context)
            for ability, context in self._captured_abilities(events, game)
            # Replacement abilities are resolved synchronously by the
            # replacement pipeline before the event reaches the normal queue.
            if ability.definition.kind is not AbilityKind.REPLACEMENT
            and ability.can_use(game.state.turn_number)
            and self.condition_evaluator.matches(ability, context, condition_state)
        )

    @staticmethod
    def _captured_abilities(events: tuple[Event, ...], game: Game):
        for event in events:
            subscriptions = game.event_dispatcher.subscriptions_for(type(event))
            contexts = game.capture_event_contexts(event)
            for subscription, context in zip(subscriptions, contexts, strict=True):
                yield subscription.ability, context

    def prepare_next(
        self, game: "Game", *, allow_choice: bool = True
    ) -> PendingTrigger | None:
        """Bind at placement, retiring executions that cannot be placed."""
        while (pending := self.trigger_queue.peek()) is not None:
            if self._await_order(
                pending, game.state.turn_number, allow_choice=allow_choice
            ):
                return None
            if pending.ability.can_use(
                game.state.turn_number
            ) and self._advance_targets(pending, game, allow_choice=allow_choice):
                return pending
            self.trigger_queue.pop()
        return None

    def _await_order(
        self, pending: PendingTrigger, turn_number: int, *, allow_choice: bool
    ) -> bool:
        candidates = self.trigger_queue.ordering_candidates(pending, turn_number)
        if len(candidates) < 2:
            return False
        if allow_choice and self.trigger_queue.order_choice is None:
            context = pending.context
            self.trigger_queue.order_choice = self._allocate_decision(
                context,
                context.controller_id,
                BindingStage.PRE_STACK,
                candidates,
                optional=False,
                kind=DecisionKind.TRIGGER_ORDER,
            )
        return True

    def decision_commands(
        self,
        decision: PendingDecision,
        game: "Game",
    ) -> list[ChooseTarget | DeclineDecision]:
        resolver = TargetResolver(game.zone_identities)
        commands: list[ChooseTarget | DeclineDecision] = [
            ChooseTarget(decision.decision_id, target)
            for target in decision.candidates
            if _decision_target_is_live(target, game, resolver, decision.kind)
        ]
        if decision.optional:
            commands.append(DeclineDecision(decision.decision_id))
        return commands

    def item_payment_decision(
        self,
        context: AbilityContext,
        kind: DecisionKind,
        candidates: tuple[DecisionTarget, ...],
    ) -> PendingDecision:
        return self._allocate_decision(
            context,
            context.controller_id,
            BindingStage.PRE_STACK,
            candidates,
            optional=True,
            kind=kind,
        )

    def resolution_decision(
        self,
        selector: ChoiceSelector,
        context: AbilityContext,
        game: "Game",
        *,
        stack_id: int,
        selected_targets: tuple[AnyTarget, ...] | None = None,
    ) -> PendingDecision:
        """Bind a resolution choice on the current board using the shared decision ID space."""
        binding_context = (
            context
            if selected_targets is None
            else replace(
                context,
                selected_targets=selected_targets,
            )
        )
        resolution = TargetResolver(game.zone_identities).resolve(
            selector,
            binding_context,
            game,
            stage=BindingStage.RESOLUTION,
        )
        if resolution.chooser_id is None:
            raise TargetResolutionError("resolution selector did not produce a choice")
        return self._new_decision(
            context,
            selector,
            resolution.chooser_id,
            resolution.candidates,
            stack_id=stack_id,
        )

    def validate_decision_response(
        self,
        decision: PendingDecision,
        command: ChooseTarget | DeclineDecision,
        actor: PlayerId,
        game: "Game",
    ) -> DecisionResult:
        if decision.decision_id != command.decision_id:
            raise TargetResolutionError("decision is no longer pending")
        if actor != decision.owner_id:
            raise TargetResolutionError("wrong player attempted target choice")
        if command not in self.decision_commands(decision, game):
            raise TargetResolutionError("decision response is no longer legal")
        if isinstance(command, DeclineDecision):
            return DecisionResult(decision.decision_id, actor, DecisionOutcome.DECLINED)
        return DecisionResult(
            decision.decision_id, actor, DecisionOutcome.SELECTED, command.target
        )

    def roll_value_decision(
        self,
        context: AbilityContext,
        *,
        stack_id: int,
        candidates: tuple[RollTarget, ...],
    ) -> PendingDecision:
        return self._allocate_decision(
            context,
            context.controller_id,
            BindingStage.RESOLUTION,
            candidates,
            optional=False,
            stack_id=stack_id,
        )

    def rule_decision(
        self,
        kind: DecisionKind,
        owner_id: PlayerId,
        source_id: str,
        candidates: tuple[ItemTarget, ...] | tuple[HandCardTarget, ...],
        game: Game,
    ) -> PendingDecision:
        """Ask for a card that a rule, and not an ability, makes a player give up."""
        # No card is the source of a rule, so the first candidate stands in for it.
        context = AbilityContext(
            source_id,
            AbilitySource(candidates[0].card_ref, kind.value, source_id),
            owner_id,
            ability_id=kind.value,
            active_player_id=game.state.active_player_id,
        )
        return self._allocate_decision(
            context,
            owner_id,
            BindingStage.RESOLUTION,
            candidates,
            optional=False,
            kind=kind,
        )

    def replacement_order_decision(
        self,
        context: AbilityContext,
        owner_id: PlayerId,
        stack_id: int | None,
        candidates: tuple[ReplacementOrderTarget, ...],
    ) -> PendingDecision:
        return self._allocate_decision(
            context,
            owner_id,
            BindingStage.RESOLUTION,
            candidates,
            optional=False,
            kind=DecisionKind.REPLACEMENT_ORDER,
            stack_id=stack_id,
        )

    def hand_discard_decision(
        self,
        context: AbilityContext,
        owner_id: PlayerId,
        stack_id: int,
        game: Game,
    ) -> PendingDecision:
        return self._allocate_decision(
            context,
            owner_id,
            BindingStage.RESOLUTION,
            tuple(
                HandCardTarget(owner_id, card)
                for card in game.state.get_player(owner_id).hand
            ),
            optional=False,
            stack_id=stack_id,
        )

    def resolution_options(
        self,
        context: AbilityContext,
        owner_id: PlayerId,
        stack_id: int,
        candidates: tuple[DecisionTarget, ...],
        *,
        optional: bool = False,
    ) -> PendingDecision:
        return self._allocate_decision(
            context,
            owner_id,
            BindingStage.RESOLUTION,
            candidates,
            optional=optional,
            stack_id=stack_id,
        )

    def pile_decision(
        self,
        context: AbilityContext,
        stack_id: int,
        candidates: tuple[PileCardTarget, ...],
        *,
        optional: bool,
    ) -> PendingDecision:
        return self._allocate_decision(
            context,
            context.controller_id,
            BindingStage.RESOLUTION,
            candidates,
            optional=optional,
            stack_id=stack_id,
        )

    def answer(
        self,
        command: ChooseTarget | DeclineDecision,
        actor: PlayerId,
        game: "Game",
    ) -> None:
        pending = self.trigger_queue.peek()
        if pending is None:
            raise TargetResolutionError("decision is no longer pending")
        decision = self.trigger_queue.order_choice or pending.choice
        if decision is None or decision.stage is not BindingStage.PRE_STACK:
            raise TargetResolutionError("decision is no longer pending")
        result = self.validate_decision_response(decision, command, actor, game)

        game.log.clear()

        if isinstance(result.target, TriggerOrderTarget):
            self.trigger_queue.choose_next(result.target)
            game.log.append(DecisionCompleted(result))
            return

        self._complete(pending, decision, result, game)
        if result.outcome is DecisionOutcome.DECLINED:
            self.trigger_queue.pop()
            return

        if result.target is None or isinstance(result.target, PileCardTarget):
            raise TargetResolutionError(
                "placement requires a live card or player target"
            )
        pending.context = replace(
            pending.context,
            selected_targets=pending.context.selected_targets + (result.target,),
        )
        pending.next_selector_index += 1

    def resolve_next(
        self, game: "Game", *, allow_choice: bool = True
    ) -> PendingTrigger | None:
        pending = self.prepare_next(game, allow_choice=allow_choice)
        if pending is None or pending.next_selector_index < len(
            pending.ability.definition.targets
        ):
            return None

        effect = self._build_trigger_effect(pending, game)
        self.trigger_queue.pop()
        pending.ability.record_use(game.state.turn_number)

        self._place_trigger(pending, effect, game)
        return pending

    @staticmethod
    def _place_trigger(
        pending: PendingTrigger, effect: Effect | PrintedSequence, game: Game
    ) -> None:
        context = pending.context
        event = context.triggering_event
        kind = StackKind.TRIGGERED_ABILITY
        label = f"Ability:{pending.ability.definition.ability_id}"
        if len(pending.ability.definition.effects) == 1:
            label += ":0"
        if (
            context.source.zone == "monster_slot"
            and isinstance(event, EventEntered)
            and context.source.card_ref == event.card_ref
        ):
            from foursouls.rulesets.common.combat import wrap_monster_event_ability

            kind = StackKind.MONSTER_EVENT
            effect = wrap_monster_event_ability(game, event.slot_index, effect)
            label = f"{event.card_name}: {context.ability_id}"
        metadata = StackMetadata(
            kind,
            StackSourceKind.for_zone(context.source.zone),
            context.source.card_ref,
            zone_entry_id=context.source.zone_entry_id,
            ability_id=context.ability_id,
            ability_instance_id=context.ability_instance_id,
        )
        game.push_to_stack(
            controller_id=context.controller_id,
            metadata=metadata,
            effect=effect,
            context=context,
            label=label,
        )

    def _build_trigger_effect(
        self, pending: PendingTrigger, game: Game
    ) -> Effect | PrintedSequence:
        definitions = pending.ability.definition.effects
        bindings = tuple(
            ResolutionChoice(selector)
            if isinstance(selector, ChoiceSelector)
            else ResolutionGroup(selector)
            for selector in pending.ability.definition.targets
            if isinstance(selector, (ChoiceSelector, AllMonstersSelector))
            and selector.stage is BindingStage.RESOLUTION
        )
        return (
            self.effect_registry.build(definitions[0], pending.context, game)
            if len(definitions) == 1
            and not bindings
            and not isinstance(
                definitions[0],
                (
                    DiscardLootFromHandDefinition,
                    HandOperationDefinition,
                    PileOperationEffect,
                    VoteToDestroyItemDefinition,
                ),
            )
            else PrintedSequence((*bindings, *definitions))
        )

    @staticmethod
    def _complete(
        pending: PendingTrigger,
        decision: PendingDecision,
        result: DecisionResult,
        game: "Game",
    ) -> None:
        pending.context = replace(
            decision.context,
            decision_results=decision.context.decision_results + (result,),
        )
        pending.choice = None
        game.log.append(DecisionCompleted(result))

    def _new_decision(
        self,
        context: AbilityContext,
        selector: ChoiceSelector,
        owner_id: PlayerId,
        candidates: tuple[DecisionTarget, ...],
        *,
        trigger_id: int | None = None,
        stack_id: int | None = None,
    ) -> PendingDecision:
        return self._allocate_decision(
            context,
            owner_id,
            selector.stage,
            candidates,
            optional=selector.optional,
            trigger_id=trigger_id,
            stack_id=stack_id,
        )

    def _allocate_decision(
        self,
        context: AbilityContext,
        owner_id: PlayerId,
        stage: BindingStage,
        candidates: tuple[DecisionTarget, ...],
        *,
        optional: bool,
        kind: DecisionKind = DecisionKind.TARGET,
        trigger_id: int | None = None,
        stack_id: int | None = None,
    ) -> PendingDecision:
        decision = PendingDecision(
            self._next_decision_id,
            owner_id,
            kind,
            stage,
            candidates,
            optional,
            replace(context, decision_owner_id=owner_id),
            trigger_id=trigger_id,
            stack_id=stack_id,
        )
        self._next_decision_id += 1
        return decision

    def _advance_targets(
        self, pending: PendingTrigger, game: "Game", *, allow_choice: bool
    ) -> bool:
        if pending.choice is not None:
            return True
        resolver = TargetResolver(game.zone_identities)
        selectors = pending.ability.definition.targets
        while pending.next_selector_index < len(selectors):
            selector = selectors[pending.next_selector_index]
            if resolver.binding_stage(selector) is BindingStage.RESOLUTION:
                pending.next_selector_index += 1
                continue
            if isinstance(selector, ChoiceSelector) and not allow_choice:
                return True
            resolution = resolver.resolve(selector, pending.context, game)
            if resolution.requires_choice:
                assert isinstance(selector, ChoiceSelector)
                assert resolution.chooser_id is not None
                decision = self._new_decision(
                    pending.context,
                    selector,
                    resolution.chooser_id,
                    resolution.candidates,
                    trigger_id=pending.pending_id,
                )
                if not decision.candidates:
                    result = DecisionResult(
                        decision.decision_id,
                        decision.owner_id,
                        DecisionOutcome.NO_ELIGIBLE_TARGET,
                    )
                    self._complete(pending, decision, result, game)
                    return False
                pending.choice = decision
                return True
            pending.context = replace(
                pending.context,
                selected_targets=pending.context.selected_targets + resolution.selected,
            )
            pending.next_selector_index += 1
        return True
