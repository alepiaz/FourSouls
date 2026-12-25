from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from foursouls.cards.validation import validate_card_ref
from foursouls.engine.controlled_effects import TREASURE_COST, shop_cost
from foursouls.engine.deck_draw import DeckDraw
from foursouls.engine.events import (
    CoinsSpent,
    PurchaseDeclared,
    PurchaseFailed,
    ShopBought,
    TreasureWouldBeAcquired,
)
from foursouls.engine.replacement import resolve_inline_amount
from foursouls.model.commands import BuyShop, BuyTreasureDeck, DeclarePurchase
from foursouls.rulesets.common.items import acquire_treasure

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.engine.game_zones import GameZones
    from foursouls.model.game_state import GameState
    from foursouls.model.refs import CardRef


@dataclass(frozen=True, slots=True)
class ExpandSlotsEffect:
    game: Game
    slots: Literal["shop", "monster"]

    def validate(self, ctx: GameState) -> bool:
        return self.game.zones is not None

    def apply(self, ctx: GameState) -> None:
        expand_slots(self.game, self.slots)


def expand_slots(game: Game, slots: Literal["shop", "monster"]) -> int:
    zones = game.zones
    if zones is None:
        raise RuntimeError("slot expansion requires game zones")
    if slots == "monster":
        index = zones.monster_slots.expand()
        game.pending_monster_refills.add(index)
        return index
    index = zones.shop_slots.expand()
    game.pending_shop_refills.add(index)
    return index


def service_pending_shop_refills(game: Game) -> None:
    zones = game.zones
    if zones is None:
        return
    due = sorted(game.pending_shop_refills)
    game.pending_shop_refills.clear()
    for index in due:
        if zones.shop_slots.is_empty(index):
            _place_shop_refill(game, index, _treasure_source(game, "shop refill"))


def _place_shop_refill(game: Game, slot_index: int, source: DeckDraw) -> None:
    zones = game.zones
    if zones is None:
        return
    drawn = source.draw()
    if drawn.cards:
        zones.shop_slots.set(slot_index, drawn.cards[0])


def _treasure_source(game: Game, use: str) -> DeckDraw:
    zones = game.zones
    if zones is None:
        raise RuntimeError(f"{use} requires game zones")
    source = zones.draw_source("treasure", game.rng)
    for ref in source.candidates(1):
        validate_card_ref(
            ref,
            "treasure",
            location=f"treasure_deck {use}",
            allow_synthetic_cards=game.allow_synthetic_cards,
        )
    return source


def on_purchase(
    game: Game, command: DeclarePurchase | BuyShop | BuyTreasureDeck
) -> None:
    if isinstance(command, DeclarePurchase):
        _declare(game)
    else:
        _buy(game, command.slot_index if isinstance(command, BuyShop) else None)


def _declare(game: Game) -> None:
    """Open the responses that come before the choice of what to buy.

    The declaration uses up the purchase, also when nothing is bought in the end.
    """
    active_id = game.state.active_player_id
    game.state.turn_flags.purchases_used += 1
    game.purchase_declared = True
    game.priority.reset_to(active_id)
    game.emit(PurchaseDeclared(active_id))


def open_purchase_choice(game: Game) -> None:
    """Let the active player choose, after every player has passed."""
    from foursouls.rulesets.common.legality import purchase_choices

    game.purchase_declared = False
    game.purchase_choice_pending = bool(purchase_choices(game))
    if not game.purchase_choice_pending:
        game.log.append(PurchaseFailed(game.state.active_player_id, None))


def _buy(game: Game, slot_index: int | None) -> None:
    """Buy the item in a shop slot, or the top card of the deck if there is no slot.

    The cost is what the choice costs now. The player who cannot pay it buys nothing.
    """
    zones = game.zones
    if zones is None:
        raise RuntimeError("a purchase requires game zones")
    active_id = game.state.active_player_id
    active = game.state.get_player(active_id)
    # The top card stays unknown until it is paid, so no proposal can name it.
    visible = None if slot_index is None else _shop_card(game, zones, slot_index)
    source = _treasure_source(game, "purchase" if visible is None else "shop refill")
    cost = TREASURE_COST if visible is None else shop_cost(active)
    reason = "treasure_deck_buy" if visible is None else "shop_buy"
    game.purchase_choice_pending = False
    if active.cents < cost:
        game.log.append(PurchaseFailed(active_id, cost))
        return

    def commit(amount: int) -> None:
        if amount == 0:
            return
        active.cents -= cost
        if visible is None or slot_index is None:
            card_ref = source.draw().cards[0]
            acquire_treasure(game, active_id, card_ref)
        else:
            card_ref = visible
            zones.shop_slots.clear(slot_index)
            acquire_treasure(game, active_id, card_ref)
            _place_shop_refill(game, slot_index, source)
        game.log.append(CoinsSpent(player_id=active_id, amount=cost, reason=reason))
        game.log.append(
            ShopBought(
                player_id=active_id,
                card_ref=card_ref,
                item_name=str(card_ref.card_id or "unknown"),
                slot_index=slot_index,
                cost=cost,
            )
        )

    proposal = TreasureWouldBeAcquired(active_id, 1, reason, visible)
    resolve_inline_amount(game, proposal, active_id, commit)


def _shop_card(game: Game, zones: GameZones, slot_index: int) -> CardRef:
    card_ref = zones.shop_slots.get(slot_index)
    assert card_ref is not None, (
        f"Slot {slot_index} is empty — legality should have prevented this"
    )
    validate_card_ref(
        card_ref,
        "treasure",
        location=f"shop_slot[{slot_index}]",
        allow_synthetic_cards=game.allow_synthetic_cards,
    )
    return card_ref
