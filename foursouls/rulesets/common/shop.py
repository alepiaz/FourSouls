from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from foursouls.cards.validation import validate_card_ref
from foursouls.engine.deck_draw import DeckDraw
from foursouls.engine.events import CoinsSpent, ShopBought, TreasureWouldBeAcquired
from foursouls.engine.replacement import resolve_inline_amount
from foursouls.rulesets.common.items import acquire_treasure
from foursouls.rulesets.common.legality import TREASURE_COST

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.model.game_state import GameState
    from foursouls.model.refs import CardRef, PlayerId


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
            _place_shop_refill(game, index, _shop_refill_source(game))


def _place_shop_refill(game: Game, slot_index: int, source: DeckDraw) -> None:
    zones = game.zones
    if zones is None:
        return
    drawn = source.draw()
    if drawn.cards:
        zones.shop_slots.set(slot_index, drawn.cards[0])


def _shop_refill_source(game: Game) -> DeckDraw:
    zones = game.zones
    if zones is None:
        raise RuntimeError("shop refill requires game zones")
    source = zones.draw_source("treasure", game.rng)
    for ref in source.candidates(1):
        validate_card_ref(
            ref,
            "treasure",
            location="treasure_deck shop refill",
            allow_synthetic_cards=game.allow_synthetic_cards,
        )
    return source


def on_buy_shop(game: Game, slot_index: int) -> None:
    """
    Handle a BuyShop command:
      1. Take the treasure card from the chosen shop slot.
      2. Deduct TREASURE_COST cents from the active player.
      3. Move the card to the active player's treasure area.
      4. Mark purchase as used for this turn.
      5. Refill the emptied slot from treasure draw supply.
      6. Emit CoinsSpent then ShopBought.

    This is an immediate action — no stack push, no priority window.
    """
    assert game.zones is not None, "on_buy_shop requires game.zones"

    active_id = game.state.active_player_id

    card_ref = game.zones.shop_slots.get(slot_index)
    assert card_ref is not None, (
        f"Slot {slot_index} is empty — legality should have prevented this"
    )

    validate_card_ref(
        card_ref,
        "treasure",
        location=f"shop_slot[{slot_index}]",
        allow_synthetic_cards=game.allow_synthetic_cards,
    )
    source = _shop_refill_source(game)

    proposal = TreasureWouldBeAcquired(active_id, 1, "shop_buy", card_ref)
    resolve_inline_amount(
        game,
        proposal,
        active_id,
        lambda amount: _commit_purchase(
            game, active_id, slot_index, card_ref, source, amount
        ),
    )


def _commit_purchase(
    game: Game,
    active_id: PlayerId,
    slot_index: int,
    card_ref: CardRef,
    source: DeckDraw,
    amount: int,
) -> None:
    game.state.turn_flags.purchase_used = True
    if amount == 0:
        return

    if game.zones is None:
        raise RuntimeError("shop purchase requires game zones")
    active = game.state.get_player(active_id)
    if (
        game.zones.shop_slots.get(slot_index) != card_ref
        or active.cents < TREASURE_COST
    ):
        return
    game.zones.shop_slots.clear(slot_index)
    active.cents -= TREASURE_COST
    acquire_treasure(game, active_id, card_ref)

    _place_shop_refill(game, slot_index, source)

    item_name = str(card_ref.card_id or "unknown")

    game.log.append(
        CoinsSpent(
            player_id=active_id,
            amount=TREASURE_COST,
            reason="shop_buy",
        )
    )
    game.log.append(
        ShopBought(
            player_id=active_id,
            card_ref=card_ref,
            item_name=item_name,
            slot_index=slot_index,
            cost=TREASURE_COST,
        )
    )
