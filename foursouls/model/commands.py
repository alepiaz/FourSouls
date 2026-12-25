from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .refs import CardRef, InstanceId
from .target import AnyTarget, DecisionTarget


class Command:
    kind: str


@dataclass(frozen=True, slots=True)
class ChooseTarget(Command):
    decision_id: int
    target: DecisionTarget
    kind: str = field(default="CHOOSE_TARGET", init=False)


@dataclass(frozen=True, slots=True)
class DeclineDecision(Command):
    decision_id: int
    kind: str = field(default="DECLINE_DECISION", init=False)


@dataclass(frozen=True, slots=True)
class PassPriority(Command):
    kind: str = "PASS"


@dataclass(frozen=True, slots=True)
class EndTurn(Command):
    kind: str = "END_TURN"


@dataclass(frozen=True, slots=True)
class PlayLoot(Command):
    card_ref: CardRef
    target: Optional[AnyTarget] = None
    kind: str = "PLAY_LOOT"


@dataclass(frozen=True, slots=True)
class ActivateCharacterAbility(Command):
    kind: str = "ACTIVATE_CHARACTER_ABILITY"


@dataclass(frozen=True, slots=True)
class DeclarePurchase(Command):
    kind: str = "DECLARE_PURCHASE"


@dataclass(frozen=True, slots=True)
class BuyTreasureDeck(Command):
    """Choose the unseen top card of the treasure deck for a declared purchase."""

    kind: str = "BUY_TREASURE_DECK"


@dataclass(frozen=True, slots=True)
class BuyShop(Command):
    """Choose a shop item for a declared purchase."""

    slot_index: int
    kind: str = "BUY_SHOP"


@dataclass(frozen=True, slots=True)
class DeclareAttack(Command):
    kind: str = "DECLARE_ATTACK"


@dataclass(frozen=True, slots=True)
class AttackMonster(Command):
    slot_index: int
    kind: str = "ATTACK_MONSTER"


@dataclass(frozen=True, slots=True)
class RollCombat(Command):
    kind: str = "ROLL_COMBAT"


@dataclass(frozen=True, slots=True)
class ActivateItem(Command):
    instance_id: InstanceId
    target: Optional[AnyTarget] = None
    ability_id: str | None = field(default=None, kw_only=True)
    kind: str = "ACTIVATE_ITEM"


@dataclass(frozen=True, slots=True)
class AttackMonsterDeck(Command):
    """Commit to an attack against the top of the monster deck."""

    kind: str = "ATTACK_MONSTER_DECK"


@dataclass(frozen=True, slots=True)
class PlaceRevealedMonster(Command):
    """Choose a slot for the revealed card after committing to the attack."""

    slot_index: int
    kind: str = "PLACE_REVEALED_MONSTER"
