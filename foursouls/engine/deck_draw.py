from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from foursouls.engine.rng import RNG
from foursouls.engine.zones import DeckZone, DiscardZone
from foursouls.model.refs import CardRef


@dataclass(frozen=True, slots=True)
class DrawResult:
    cards: tuple[CardRef, ...]
    shortfall: int


@dataclass(frozen=True, slots=True)
class DeckDraw:
    deck: DeckZone[CardRef]
    discard: DiscardZone[CardRef]
    rng: RNG

    def available(self) -> bool:
        return not self.deck.empty() or not self.discard.empty()

    def recycle_if_empty(self) -> None:
        if self.deck.empty() and not self.discard.empty():
            self.deck.put_many_on_top(self.discard.cards)
            self.discard.cards.clear()
            self.deck.shuffle(self.rng)

    def candidates(self, count: int) -> Iterator[CardRef]:
        """Cards that could be drawn, for preflight checks before committing."""
        if count > 0:
            yield from reversed(self.deck.cards[-count:])
        if count > len(self.deck):
            yield from self.discard.cards

    def draw(self, count: int = 1) -> DrawResult:
        if count < 0:
            raise ValueError("Draw count must be nonnegative")
        if count == 0:
            return DrawResult((), 0)

        from_deck = min(count, len(self.deck))
        cards = self.deck.draw(from_deck)
        remaining = count - from_deck
        self.recycle_if_empty()
        cards.extend(self.deck.draw(min(remaining, len(self.deck))))
        return DrawResult(tuple(cards), count - len(cards))
