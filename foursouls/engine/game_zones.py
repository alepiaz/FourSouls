from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from foursouls.engine.deck_draw import DeckDraw
from foursouls.engine.rng import RNG
from foursouls.engine.zones import DeckZone, DiscardZone, SlotsZone
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.refs import CardRef

DeckKind = Literal["loot", "treasure", "monster"]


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

    def draw_source(self, kind: DeckKind, rng: RNG) -> DeckDraw:
        if kind == "loot":
            return DeckDraw(self.loot_deck, self.loot_discard, rng)
        if kind == "treasure":
            return DeckDraw(self.treasure_deck, self.treasure_discard, rng)
        return DeckDraw(self.monster_deck, self.monster_discard, rng)
