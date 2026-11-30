from typing import Literal

DeckKind = Literal["loot", "treasure", "monster"]
PileKind = Literal["deck", "discard"]
PileDestination = Literal["top", "bottom", "discard", "retired"]
