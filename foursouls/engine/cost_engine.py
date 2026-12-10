from __future__ import annotations

from collections.abc import Iterable

from foursouls.model.abilities import (
    AbilityInstance,
    CostDefinition,
    PayCentsCost,
    RemoveSourceCountersCost,
    TapSourceCost,
)
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState


class CostPaymentError(ValueError):
    pass


class CostEngine:
    def can_pay_all(
        self,
        ability: AbilityInstance,
        costs: Iterable[CostDefinition],
        game,
    ) -> bool:
        return self.can_pay(
            game.state.get_player(ability.controller_id),
            _source_item(ability, game),
            costs,
        )

    def pay_all(
        self,
        ability: AbilityInstance,
        costs: Iterable[CostDefinition],
        game,
    ) -> None:
        self.pay(
            game.state.get_player(ability.controller_id),
            _source_item(ability, game),
            costs,
        )

    def can_pay(
        self,
        player: PlayerState,
        source: ItemInPlay | None,
        costs: Iterable[CostDefinition],
    ) -> bool:
        costs = tuple(costs)
        if player.cents < sum(c.amount for c in costs if isinstance(c, PayCentsCost)):
            return False
        tap_count = sum(isinstance(c, TapSourceCost) for c in costs)
        if tap_count and (tap_count > 1 or source is None or source.is_tapped):
            return False
        return _counters_affordable(source, costs)

    def pay(
        self,
        player: PlayerState,
        source: ItemInPlay | None,
        costs: Iterable[CostDefinition],
    ) -> None:
        costs = tuple(costs)
        if not self.can_pay(player, source, costs):
            raise CostPaymentError("ability costs cannot be paid")

        for cost in costs:
            if isinstance(cost, PayCentsCost):
                player.cents -= cost.amount
            elif source is not None:
                if isinstance(cost, TapSourceCost):
                    source.tap()
                elif isinstance(cost, RemoveSourceCountersCost):
                    source.counters[cost.counter] -= cost.amount


def _counters_affordable(
    source: ItemInPlay | None, costs: tuple[CostDefinition, ...]
) -> bool:
    counters: dict[str, int] = {}
    for cost in costs:
        if isinstance(cost, RemoveSourceCountersCost):
            counters[cost.counter] = counters.get(cost.counter, 0) + cost.amount
        elif not isinstance(cost, (PayCentsCost, TapSourceCost)):
            return False
    return not counters or (
        source is not None
        and all(
            source.counters.get(name, 0) >= amount for name, amount in counters.items()
        )
    )


class AbilityActivationManager:
    def __init__(self, cost_engine: CostEngine | None = None) -> None:
        self.cost_engine = cost_engine or CostEngine()

    def can_activate(self, ability: AbilityInstance, game) -> bool:
        return ability.can_use(game.state.turn_number) and self.cost_engine.can_pay_all(
            ability,
            ability.definition.costs,
            game,
        )

    def commit(self, ability: AbilityInstance, game) -> None:
        if not self.can_activate(ability, game):
            raise CostPaymentError("ability usage limit or cost prevents activation")
        self.cost_engine.pay_all(
            ability,
            ability.definition.costs,
            game,
        )
        ability.record_use(game.state.turn_number)


def _source_item(ability: AbilityInstance, game):
    player = game.state.get_player(ability.controller_id)
    candidates = []
    if player.character is not None:
        candidates.append(player.character)
    candidates.extend(player.items)
    return next(
        (item for item in candidates if item.card_ref == ability.source.card_ref),
        None,
    )
