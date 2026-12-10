from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from foursouls.engine.events import (
    CardWouldBeDestroyed,
    DecisionCompleted,
    DestructionCommitted,
)
from foursouls.model.abilities import DestroyItemsCost, GiveItemsCost
from foursouls.model.decisions import DecisionKind
from foursouls.model.target import ItemTarget, PlayerTarget
from foursouls.rulesets.common.movement import commit_item_transfers

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.model.abilities import AbilityContext, CostDefinition
    from foursouls.model.commands import ActivateItem, ChooseTarget, DeclineDecision
    from foursouls.model.decisions import PendingDecision
    from foursouls.model.item_in_play import ItemInPlay
    from foursouls.model.player_state import PlayerState
    from foursouls.model.refs import PlayerId
    from foursouls.model.target import DecisionTarget


@dataclass(slots=True)
class ItemPayment:
    command: ActivateItem
    context: AbilityContext
    destroy_count: int
    give_count: int
    destroy: tuple[ItemTarget, ...] = ()
    give: tuple[ItemTarget, ...] = ()
    recipient: PlayerTarget | None = None
    decision: PendingDecision | None = None

    def next_options(
        self, game: Game
    ) -> tuple[DecisionKind, tuple[DecisionTarget, ...]] | None:
        player = game.state.get_player(self.context.controller_id)
        remaining = self._unselected(game, player)
        if len(self.destroy) < self.destroy_count:
            return DecisionKind.DESTROY_PAYMENT_ITEM, _destructible(game, remaining)
        if len(self.give) < self.give_count:
            return DecisionKind.GIVE_PAYMENT_ITEM, tuple(remaining)
        if self.give_count and self.recipient is None:
            return DecisionKind.ITEM_PAYMENT_RECIPIENT, tuple(
                PlayerTarget(seat)
                for seat in game.state.turn_order
                if seat != player.player_id
            )
        return None

    def _unselected(
        self, game: Game, player: PlayerState
    ) -> dict[ItemTarget, ItemInPlay]:
        return {
            target: item
            for target, item in _live_items(game, player).items()
            if target not in self.destroy and target not in self.give
        }

    def select(self, kind: DecisionKind, target: DecisionTarget) -> None:
        if isinstance(target, PlayerTarget):
            self.recipient = target
        elif (
            isinstance(target, ItemTarget) and kind is DecisionKind.DESTROY_PAYMENT_ITEM
        ):
            self.destroy += (target,)
        elif isinstance(target, ItemTarget):
            self.give += (target,)
        else:
            raise ValueError("invalid item payment target")


def item_cost_counts(costs: tuple[CostDefinition, ...]) -> tuple[int, int]:
    return (
        sum(cost.amount for cost in costs if isinstance(cost, DestroyItemsCost)),
        sum(cost.amount for cost in costs if isinstance(cost, GiveItemsCost)),
    )


def can_select_items(game: Game, player: PlayerState, counts: tuple[int, int]) -> bool:
    destroy, give = counts
    if not (destroy or give):
        return True
    items = _live_items(game, player)
    return (
        destroy + give <= len(items)
        and (not destroy or destroy <= len(_destructible(game, items)))
        and (not give or len(game.state.turn_order) > 1)
    )


def _live_items(game: Game, player: PlayerState) -> dict[ItemTarget, ItemInPlay]:
    return {
        ItemTarget(player.player_id, item.card_ref, source.zone_entry_id): item
        for item in player.items
        if (source := game.zone_identities.active_source(item.card_ref, zone="item"))
        is not None
    }


def _destructible(
    game: Game, items: dict[ItemTarget, ItemInPlay]
) -> tuple[ItemTarget, ...]:
    return tuple(
        target
        for target, item in items.items()
        if not item.eternal
        and not game.replacements.has_registered_replacement(
            CardWouldBeDestroyed(target.card_ref), game
        )
    )


def advance_item_payment(game: Game, payment: ItemPayment) -> None:
    options = payment.next_options(game)
    if options is None:
        from foursouls.rulesets.common.items import on_activate_item

        game.item_payment = None
        on_activate_item(game, payment.command, payment=payment)
    else:
        kind, candidates = options
        payment.decision = game.ability_engine.item_payment_decision(
            payment.context, kind, candidates
        )
        game.item_payment = payment


def answer_item_payment(
    game: Game,
    payment: ItemPayment,
    command: ChooseTarget | DeclineDecision,
    actor: PlayerId,
) -> None:
    decision = payment.decision
    if decision is None:
        raise ValueError("item payment decision is no longer pending")
    result = game.ability_engine.validate_decision_response(
        decision, command, actor, game
    )
    game.log.clear()
    game.log.append(DecisionCompleted(result))
    if result.target is None:
        game.item_payment = None
        return
    payment.select(decision.kind, result.target)
    advance_item_payment(game, payment)


def commit_item_payment(game: Game, payment: ItemPayment) -> None:
    """Commit selections already checked by the owner-bound decision sequence."""
    from foursouls.rulesets.common.effects import DestroyItemEffect

    zones = game.zones
    if zones is None:
        raise RuntimeError("item payment requires initialized zones")
    for target in payment.destroy:
        DestroyItemEffect(
            target.player_id,
            target.card_ref,
            zones.treasure_discard,
            target=target,
            zone_identities=game.zone_identities,
            on_remove=lambda ref: game.retire_play_card(ref, "item"),
            log=game.log,
            zones=zones,
        ).apply(game.state)
    recipient = payment.recipient
    given = (
        commit_item_transfers(
            game, tuple((target, recipient.player_id) for target in payment.give)
        )
        if recipient is not None
        else ()
    )
    destroyed = tuple(
        DestructionCommitted(target.card_ref) for target in payment.destroy
    )
    game.emit_simultaneous((*destroyed, *given))
