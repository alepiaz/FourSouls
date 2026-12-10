from __future__ import annotations

from itertools import combinations, permutations
from typing import TYPE_CHECKING

from foursouls.engine.events import DestructionCommitted
from foursouls.model.abilities import DestroyItemsCost, GiveItemsCost
from foursouls.model.commands import ActivateItemWithPayment
from foursouls.model.target import ItemTarget, PlayerTarget
from foursouls.rulesets.common.movement import commit_item_transfers

if TYPE_CHECKING:
    from collections.abc import Iterator

    from foursouls.engine.game_loop import Game
    from foursouls.model.abilities import CostDefinition
    from foursouls.model.commands import ActivateItem
    from foursouls.model.player_state import PlayerState


def payment_options(
    game: Game,
    player: PlayerState,
    costs: tuple[CostDefinition, ...],
    command: ActivateItem,
) -> Iterator[ActivateItem]:
    destroy_count = sum(
        cost.amount for cost in costs if isinstance(cost, DestroyItemsCost)
    )
    give_count = sum(cost.amount for cost in costs if isinstance(cost, GiveItemsCost))
    if not (destroy_count or give_count):
        yield command
        return

    for destroyed, given, recipient in _selections(
        game, player, destroy_count, give_count
    ):
        yield ActivateItemWithPayment(
            command.instance_id,
            command.target,
            ability_id=command.ability_id,
            destroy=destroyed,
            give=given,
            recipient=recipient,
        )


def _live_items(game: Game, player: PlayerState):
    return {
        ItemTarget(player.player_id, item.card_ref, source.zone_entry_id): item
        for item in player.items
        if (source := game.zone_identities.active_source(item.card_ref, zone="item"))
        is not None
    }


def _recipients(
    game: Game, player: PlayerState, give_count: int
) -> tuple[PlayerTarget | None, ...]:
    if not give_count:
        return (None,)
    return tuple(
        PlayerTarget(seat) for seat in game.state.turn_order if seat != player.player_id
    )


def _selections(
    game: Game, player: PlayerState, destroy_count: int, give_count: int
) -> Iterator[
    tuple[tuple[ItemTarget, ...], tuple[ItemTarget, ...], PlayerTarget | None]
]:
    live = _live_items(game, player)
    if len(live) < destroy_count + give_count:
        return
    recipients = _recipients(game, player, give_count)
    destructible = tuple(target for target, item in live.items() if not item.eternal)
    for destroyed in permutations(destructible, destroy_count):
        remaining = tuple(target for target in live if target not in destroyed)
        for given in combinations(remaining, give_count):
            for recipient in recipients:
                yield destroyed, given, recipient


def commit_item_payment(game: Game, command: ActivateItemWithPayment) -> None:
    """Commit selections already checked by the authoritative legal-action query."""
    from foursouls.rulesets.common.effects import DestroyItemEffect

    zones = game.zones
    if zones is None:
        raise RuntimeError("item payment requires initialized zones")
    for target in command.destroy:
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
    recipient = command.recipient
    given = (
        commit_item_transfers(
            game, tuple((target, recipient.player_id) for target in command.give)
        )
        if recipient is not None
        else ()
    )
    destroyed = tuple(
        DestructionCommitted(target.card_ref) for target in command.destroy
    )
    game.emit_simultaneous((*destroyed, *given))
