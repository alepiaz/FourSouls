from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Union

from .piles import DeckKind, PileKind
from .refs import CardRef, PlayerId

if TYPE_CHECKING:
    from .monster_in_play import MonsterInPlay


@dataclass(frozen=True, slots=True)
class PlayerTarget:
    player_id: PlayerId


@dataclass(frozen=True, slots=True)
class MonsterTarget:
    """Bound card target, or a legacy slot request to bind on command submission."""

    slot_index: int
    card_ref: CardRef | None = None
    zone_entry_id: str | None = None

    def __post_init__(self) -> None:
        if (self.card_ref is None) != (self.zone_entry_id is None):
            raise ValueError("a bound monster target requires both identities")

    def matches(self, monster: MonsterInPlay | None) -> bool:
        return (
            monster is not None
            and not monster.is_event
            and (
                self.zone_entry_id is None
                or (
                    monster.card_ref == self.card_ref
                    and monster.zone_entry_id == self.zone_entry_id
                )
            )
        )


@dataclass(frozen=True, slots=True)
class SoulTarget:
    player_id: PlayerId
    card_ref: CardRef
    zone_entry_id: str | None = None


@dataclass(frozen=True, slots=True)
class CurseTarget:
    player_id: PlayerId
    card_ref: CardRef
    zone_entry_id: str | None = None


@dataclass(frozen=True, slots=True)
class ItemTarget:
    player_id: PlayerId
    card_ref: CardRef
    zone_entry_id: str | None = None


@dataclass(frozen=True, slots=True)
class CharacterTarget:
    player_id: PlayerId
    card_ref: CardRef
    zone_entry_id: str | None = None


@dataclass(frozen=True, slots=True)
class StackItemTarget:
    stack_id: int


@dataclass(frozen=True, slots=True)
class RollTarget:
    stack_id: int
    value: int | None = None

    def __post_init__(self) -> None:
        if type(self.stack_id) is not int or self.stack_id < 1:
            raise ValueError("roll target requires a positive stack ID")
        if self.value is not None and type(self.value) is not int:
            raise ValueError("roll target value must be an integer")


@dataclass(frozen=True, slots=True)
class PileCardTarget:
    deck: DeckKind
    pile: PileKind
    offset: int
    card_ref: CardRef


@dataclass(frozen=True, slots=True)
class PileTarget:
    """A deck or a discard. Its top card is known only when the ability resolves."""

    deck: DeckKind
    pile: PileKind


@dataclass(frozen=True, slots=True)
class HandCardTarget:
    player_id: PlayerId
    card_ref: CardRef


@dataclass(frozen=True, slots=True)
class ShopItemTarget:
    slot_index: int
    card_ref: CardRef


@dataclass(frozen=True, slots=True)
class ItemVoteTarget:
    item: ItemTarget | ShopItemTarget


@dataclass(frozen=True, slots=True)
class TriggerOrderTarget:
    pending_id: int


@dataclass(frozen=True, slots=True)
class ReplacementOrderTarget:
    ability_instance_id: str


AnyTarget = Union[
    PlayerTarget,
    MonsterTarget,
    SoulTarget,
    CurseTarget,
    ItemTarget,
    CharacterTarget,
    StackItemTarget,
    RollTarget,
    PileTarget,
]

DecisionTarget = (
    AnyTarget
    | PileCardTarget
    | HandCardTarget
    | ItemVoteTarget
    | TriggerOrderTarget
    | ReplacementOrderTarget
)
