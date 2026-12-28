from __future__ import annotations

from dataclasses import dataclass, field

from foursouls.engine.bonus_souls import BonusSoulZone
from foursouls.engine.deck_draw import DeckDraw
from foursouls.engine.rng import RNG
from foursouls.engine.zones import DeckZone, DiscardZone, SlotsZone
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.piles import DeckKind, PileDestination, PileKind
from foursouls.model.refs import CardRef, InstanceId
from foursouls.model.target import PileCardTarget, PileTarget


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
    bonus_souls: BonusSoulZone = field(default_factory=BonusSoulZone)

    def draw_source(self, kind: DeckKind, rng: RNG) -> DeckDraw:
        deck, discard = self.piles(kind)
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
        return self.piles(origin)[1], f"{origin}_discard"

    def piles(self, kind: DeckKind) -> tuple[DeckZone[CardRef], DiscardZone[CardRef]]:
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
        if not self._can_take_pile_card(target):
            return False
        cards = self.pile_cards(target.deck, target.pile)
        card = cards.pop(-target.offset - 1)
        self.hold_detached(card, target.deck)
        if target.pile == "deck":
            self.draw_source(target.deck, rng).recycle_if_empty()
        return True

    def has_top(self, target: PileTarget, rng: RNG) -> bool:
        """Say whether a pile can give a card. A deck can also use its discard."""
        source = self.draw_source(target.deck, rng)
        if target.pile == "deck":
            return source.available()
        return not source.discard.empty()

    def move_top(self, target: PileTarget, rng: RNG) -> CardRef | None:
        """Move the top card of a deck into its discard, or the other way round."""
        if not self.has_top(target, rng):
            return None
        source = self.draw_source(target.deck, rng)
        if target.pile == "discard":
            card = source.discard.cards.pop()
            source.deck.put_on_top(card)
            return card
        source.recycle_if_empty()
        card = source.deck.cards.pop()
        source.discard.add(card)
        # The moved card is part of the discard that becomes the new deck.
        source.recycle_if_empty()
        return card

    def return_discard_to_top(
        self, kind: DeckKind, targets: tuple[PileCardTarget, ...]
    ) -> bool:
        """Move an ordered selection atomically, with the first choice on top."""
        refs = {target.card_ref.instance_id for target in targets}
        if len(refs) != len(targets) or not all(
            target.deck == kind
            and target.pile == "discard"
            and self._can_take_pile_card(target)
            for target in targets
        ):
            return False
        deck, discard = self.piles(kind)
        discard.cards[:] = [
            card for card in discard.cards if card.instance_id not in refs
        ]
        for target in reversed(targets):
            deck.put_on_top(target.card_ref)
        return True

    def _can_take_pile_card(self, target: PileCardTarget) -> bool:
        return (
            self.matches_pile_card(target)
            and self.can_hold(target.card_ref)
            and self.origins.get(target.card_ref.instance_id, target.deck)
            == target.deck
        )

    def can_hold(self, card: CardRef) -> bool:
        from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY

        return (
            card.card_id not in BONUS_SOUL_REGISTRY
            and card.instance_id not in self.holding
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
        deck, discard = self.piles(kind)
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
