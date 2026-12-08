from __future__ import annotations

from dataclasses import dataclass, field

from foursouls.engine.deck_draw import DeckDraw
from foursouls.engine.rng import RNG
from foursouls.engine.zones import DeckZone, DiscardZone, SlotsZone
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.piles import DeckKind, PileDestination, PileKind
from foursouls.model.refs import CardRef, InstanceId
from foursouls.model.target import PileCardTarget


@dataclass(slots=True)
class GameZones:
    """All shared game zones. Owned by Game, not GameState."""

    loot_deck: DeckZone[CardRef]
    loot_discard: DiscardZone[CardRef]

    treasure_deck: DeckZone[CardRef]
    treasure_discard: DiscardZone[CardRef]

    monster_deck: DeckZone[CardRef]
    monster_discard: DiscardZone[CardRef]

    shop_slots: SlotsZone[CardRef]
    monster_slots: SlotsZone[MonsterInPlay]
    origins: dict[InstanceId, DeckKind] = field(default_factory=dict)
    holding: dict[InstanceId, tuple[DeckKind, CardRef]] = field(default_factory=dict)
    retired: dict[InstanceId, tuple[DeckKind, CardRef]] = field(default_factory=dict)

    def draw_source(self, kind: DeckKind, rng: RNG) -> DeckDraw:
        deck, discard = self._piles(kind)
        return DeckDraw(deck, discard, rng)

    def item_origin(self, card: CardRef) -> DeckKind:
        """Find an item's deck origin, including low-level fixture items."""
        origin = self.origins.get(card.instance_id)
        if origin is None:
            # Low-level fixtures may construct zones without the setup origin map.
            from foursouls.cards.loot import is_trinket

            origin = "loot" if is_trinket(card.card_id) else "treasure"
            self.origins[card.instance_id] = origin
        if origin not in ("loot", "treasure"):
            raise ValueError(f"item {card.instance_id} has invalid origin: {origin}")
        return origin

    def item_discard(self, card: CardRef) -> tuple[DiscardZone[CardRef], str]:
        """Return the discard pile of an item's original physical deck."""
        origin = self.item_origin(card)
        return self._piles(origin)[1], f"{origin}_discard"

    def _piles(self, kind: DeckKind) -> tuple[DeckZone[CardRef], DiscardZone[CardRef]]:
        if kind == "loot":
            return self.loot_deck, self.loot_discard
        if kind == "treasure":
            return self.treasure_deck, self.treasure_discard
        if kind == "monster":
            return self.monster_deck, self.monster_discard
        raise ValueError(f"unknown deck: {kind}")

    def take_into_holding(
        self,
        target: PileCardTarget,
        rng: RNG,
    ) -> bool:
        """Move a previously identified physical card, checking its live pile position."""
        if not self.matches_pile_card(target):
            return False
        iid = target.card_ref.instance_id
        if (
            not self.can_hold(target.card_ref)
            or self.origins.get(iid, target.deck) != target.deck
        ):
            return False
        cards = self.pile_cards(target.deck, target.pile)
        card = cards.pop(-target.offset - 1)
        self.hold_detached(card, target.deck)
        if target.pile == "deck":
            self.draw_source(target.deck, rng).recycle_if_empty()
        return True

    def can_hold(self, card: CardRef) -> bool:
        return (
            card.instance_id not in self.holding
            and card.instance_id not in self.retired
        )

    def hold_detached(self, card: CardRef, origin: DeckKind) -> None:
        """Accept a card after the owning operation removes it from its source."""
        if not self.can_hold(card):
            raise ValueError("physical card is already held or retired")
        self.holding[card.instance_id] = (
            self.origins.setdefault(card.instance_id, origin),
            card,
        )

    def pile_cards(self, kind: DeckKind, pile: PileKind) -> list[CardRef]:
        deck, discard = self._piles(kind)
        return deck.cards if pile == "deck" else discard.cards

    def matches_pile_card(self, target: PileCardTarget) -> bool:
        cards = self.pile_cards(target.deck, target.pile)
        return (
            0 <= target.offset < len(cards)
            and cards[-target.offset - 1] == target.card_ref
        )

    def move_held(
        self, card_id: InstanceId, destination: PileDestination, rng: RNG
    ) -> bool:
        held = self.holding.get(card_id)
        if held is None:
            return False
        origin, card = held
        source = self.draw_source(origin, rng)
        match destination:
            case "top":
                source.deck.put_on_top(card)
            case "bottom":
                source.deck.put_on_bottom(card)
            case "discard":
                source.discard.add(card)
            case "retired":
                self.retired[card_id] = held
            case _:
                raise ValueError(f"unknown pile destination: {destination}")
        del self.holding[card_id]
        return True
