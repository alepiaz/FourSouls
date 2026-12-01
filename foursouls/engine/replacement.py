from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from foursouls.engine.condition_evaluator import (
    ConditionEvaluationState,
    ConditionEvaluator,
)
from foursouls.engine.continuation import Complete, WaitForDecision
from foursouls.engine.events import (
    CardsWouldBeDrawn,
    CardWouldBeDestroyed,
    CoinsWouldBeGained,
    CoinsWouldBeLost,
    DamageWouldBeDealt,
    Event,
    MonsterDeathWouldOccur,
    PreventionWouldBeGranted,
    TreasureWouldBeAcquired,
)
from foursouls.engine.printed_sequence import PrintedSequence
from foursouls.engine.target_resolver import TargetResolver
from foursouls.model.abilities import (
    AbilityContext,
    AbilityInstance,
    AbilityKind,
    ModifyEventAmountEffect,
    PreventEventEffect,
)
from foursouls.model.decisions import DecisionResult
from foursouls.model.effects import Effect
from foursouls.model.game_state import GameState
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import ReplacementOrderTarget

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.engine.stack import StackItem


class ReplacementPipelineError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class DamageReplacementResult:
    original_amount: int
    amount: int
    prevented: bool
    applied_ability_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EventReplacementResult:
    prevented: bool
    applied_ability_ids: tuple[str, ...]


@runtime_checkable
class ReplaceableDamage(Effect, Protocol):
    def damage_proposal(self) -> DamageWouldBeDealt: ...

    def commit_damage(
        self, ctx: GameState, proposal: DamageWouldBeDealt, amount: int
    ) -> None: ...


@dataclass(slots=True)
class DamageReplacementProgress:
    pipeline: ReplacementPipeline
    current: DamageWouldBeDealt
    remaining: set[str]
    applied: list[str]
    prevented: bool = False

    def candidates(
        self, game: Game
    ) -> dict[str, tuple[AbilityInstance, AbilityContext]]:
        if self.current.amount <= 0 or self.prevented or not self.remaining:
            return {}
        return {
            ability.instance_id: (ability, context)
            for ability, context in self.pipeline._matching(self.current, game)
            if ability.instance_id in self.remaining
        }

    def apply(
        self, candidate: tuple[AbilityInstance, AbilityContext], game: Game
    ) -> None:
        ability, context = candidate
        self.remaining.remove(ability.instance_id)
        amount, self.prevented, changed = self.pipeline._apply_amount_replacement(
            ability, context, self.current.amount, game
        )
        self.current = replace(self.current, amount=amount)
        if changed:
            self.applied.append(ability.instance_id)


@dataclass(frozen=True, slots=True)
class DamageReplacementSequence(PrintedSequence):
    damage: ReplaceableDamage
    progress: DamageReplacementProgress

    @property
    def instruction_keys(self) -> tuple[str, ...]:
        return ("replace_damage",)

    def advance(self, execution, stack_id, game, *, run=None):
        def resolve(frame, key, response):
            del key
            progress = self.progress
            if isinstance(response, DecisionResult) and isinstance(
                response.target, ReplacementOrderTarget
            ):
                selected = progress.candidates(game)[
                    response.target.ability_instance_id
                ]
                progress.apply(selected, game)
            while candidates := progress.candidates(game):
                if len(candidates) > 1:
                    owner = (
                        progress.current.target_player_id or game.state.active_player_id
                    )
                    return WaitForDecision(
                        game.ability_engine.replacement_order_decision(
                            frame.context,
                            owner,
                            stack_id,
                            tuple(ReplacementOrderTarget(key) for key in candidates),
                        )
                    )
                progress.apply(next(iter(candidates.values())), game)
            self.damage.commit_damage(
                game.state, progress.current, progress.current.amount
            )
            return Complete(True)

        return PrintedSequence.advance(
            self, execution, stack_id, game, run=run or resolve
        )


def prepare_damage_resolution(item: StackItem, game: Game) -> StackItem:
    if item.metadata.kind not in (StackKind.COMBAT_DAMAGE, StackKind.ABILITY_DAMAGE):
        return item
    damage = item.effect
    if not isinstance(damage, ReplaceableDamage) or not damage.validate(game.state):
        return item
    if len(game.event_dispatcher.subscriptions_for(DamageWouldBeDealt)) < 2:
        return item
    proposal = damage.damage_proposal()
    progress = game.replacements.begin_damage(proposal, game)
    candidates = progress.candidates(game)
    if not candidates or len(progress.remaining) < 2:
        return item
    game.log.append(proposal)
    _, first = next(iter(candidates.values()))
    context = replace(first, controller_id=item.controller_id)
    return replace(
        item,
        context=context,
        effect=DamageReplacementSequence((), damage, progress),
    )


class ReplacementPipeline:
    def __init__(
        self,
        condition_evaluator: ConditionEvaluator | None = None,
    ) -> None:
        self.condition_evaluator = condition_evaluator or ConditionEvaluator()

    def apply_coin_gain(self, event: CoinsWouldBeGained, game) -> int:
        return self.apply_amount(event, game).amount

    def apply_damage(self, event: DamageWouldBeDealt, game) -> DamageReplacementResult:
        progress = self.begin_damage(event, game)
        while candidates := progress.candidates(game):
            progress.apply(next(iter(candidates.values())), game)
        return DamageReplacementResult(
            event.amount,
            progress.current.amount,
            progress.prevented,
            tuple(progress.applied),
        )

    def begin_damage(
        self, event: DamageWouldBeDealt, game: Game
    ) -> DamageReplacementProgress:
        game.sync_monster_abilities()
        return DamageReplacementProgress(
            self,
            event,
            {
                entry.ability.instance_id
                for entry in game.event_dispatcher.subscriptions_for(DamageWouldBeDealt)
                if entry.ability.definition.kind is AbilityKind.REPLACEMENT
            },
            [],
        )

    def _apply_amount_replacement(self, ability, context, amount: int, game):
        context = self._resolve_targets(ability, context, game)
        changed = prevented = False
        for definition in ability.definition.effects:
            if isinstance(definition, ModifyEventAmountEffect):
                amount = max(0, amount + definition.delta)
                changed = True
            elif isinstance(definition, PreventEventEffect):
                amount = 0
                prevented = changed = True
            else:
                effect = game.ability_engine.effect_registry.build(
                    definition, context, game
                )
                if effect.validate(game.state):
                    effect.apply(game.state)
                    changed = True
        if changed:
            ability.record_use(game.state.turn_number)
        return amount, prevented, changed

    def apply_amount(
        self,
        event: DamageWouldBeDealt
        | CoinsWouldBeGained
        | CoinsWouldBeLost
        | CardsWouldBeDrawn
        | TreasureWouldBeAcquired
        | CardWouldBeDestroyed
        | PreventionWouldBeGranted,
        game,
    ) -> DamageReplacementResult:
        amount = event.amount
        prevented = False
        applied = []

        for ability, context in self._matching(event, game):
            amount, prevented, changed = self._apply_amount_replacement(
                ability, context, amount, game
            )
            if changed:
                applied.append(ability.instance_id)
            if prevented:
                break

        return DamageReplacementResult(
            original_amount=event.amount,
            amount=amount,
            prevented=prevented,
            applied_ability_ids=tuple(applied),
        )

    def apply_monster_death(
        self,
        event: MonsterDeathWouldOccur,
        game,
    ) -> EventReplacementResult:
        prevented = False
        applied = []

        for ability, context in self._matching(event, game):
            context = self._resolve_targets(ability, context, game)
            changed = False

            for definition in ability.definition.effects:
                if isinstance(definition, PreventEventEffect):
                    prevented = True
                    changed = True
                elif isinstance(definition, ModifyEventAmountEffect):
                    raise ReplacementPipelineError(
                        "monster-death replacement cannot modify an amount"
                    )
                else:
                    effect = game.ability_engine.effect_registry.build(
                        definition,
                        context,
                        game,
                    )
                    if effect.validate(game.state):
                        effect.apply(game.state)
                        changed = True

            if changed:
                ability.record_use(game.state.turn_number)
                applied.append(ability.instance_id)
            if prevented:
                break

        return EventReplacementResult(
            prevented=prevented,
            applied_ability_ids=tuple(applied),
        )

    def _matching(self, event: Event, game):
        game.sync_monster_abilities()
        subscriptions = game.event_dispatcher.subscriptions_for(type(event))
        contexts = game.capture_event_contexts(event)
        state = ConditionEvaluationState(
            active_zone_entry_ids=game.zone_identities.active_zone_entry_ids
        )

        for subscription, context in zip(
            subscriptions,
            contexts,
            strict=True,
        ):
            ability = subscription.ability
            if ability.definition.kind is not AbilityKind.REPLACEMENT:
                continue
            if not ability.can_use(game.state.turn_number):
                continue
            if self.condition_evaluator.matches(ability, context, state):
                yield ability, context

    @staticmethod
    def _resolve_targets(ability, context, game):
        resolver = TargetResolver(game.zone_identities)
        for selector in ability.definition.targets:
            resolution = resolver.resolve(
                selector,
                context,
                game,
            )
            if resolution.requires_choice:
                raise ReplacementPipelineError(
                    "replacement effects cannot pause for a target choice"
                )
            context = replace(
                context,
                selected_targets=(context.selected_targets + resolution.selected),
            )
        return context
