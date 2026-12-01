from __future__ import annotations

from dataclasses import dataclass, replace

from foursouls.engine.condition_evaluator import (
    ConditionEvaluationState,
    ConditionEvaluator,
)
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
from foursouls.engine.target_resolver import TargetResolver
from foursouls.model.abilities import (
    AbilityKind,
    ModifyEventAmountEffect,
    PreventEventEffect,
)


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


class ReplacementPipeline:
    def __init__(
        self,
        condition_evaluator: ConditionEvaluator | None = None,
    ) -> None:
        self.condition_evaluator = condition_evaluator or ConditionEvaluator()

    def apply_coin_gain(self, event: CoinsWouldBeGained, game) -> int:
        return self.apply_amount(event, game).amount

    def apply_damage(self, event: DamageWouldBeDealt, game) -> DamageReplacementResult:
        amount = event.amount
        applied = []
        prevented = False
        game.sync_monster_abilities()
        remaining = {
            entry.ability.instance_id
            for entry in game.event_dispatcher.subscriptions_for(DamageWouldBeDealt)
        }
        while amount > 0 and not prevented:
            current = replace(event, amount=amount)
            candidate = next(
                (
                    (ability, context)
                    for ability, context in self._matching(current, game)
                    if ability.instance_id in remaining
                ),
                None,
            )
            if candidate is None:
                break
            ability, context = candidate
            remaining.remove(ability.instance_id)
            amount, prevented, changed = self._apply_amount_replacement(
                ability, context, amount, game
            )
            if changed:
                applied.append(ability.instance_id)
        return DamageReplacementResult(event.amount, amount, prevented, tuple(applied))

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
