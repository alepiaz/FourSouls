from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Dict

from .refs import CardRef, PlayerId


class Phase(enum.Enum):
    START = "START"
    ACTION = "ACTION"
    END = "END"


class NextStep(enum.Enum):
    """What happens when every player passes in a row."""

    STACK = "stack"  # the top entry of the stack resolves
    TURN_LOOT = "turn_loot"
    ACTION_PHASE = "action_phase"
    PURCHASE = "purchase"  # the active player chooses what to buy
    NO_PURCHASE = "no_purchase"  # there is nothing that they can pay
    ATTACK_TARGET = "attack_target"  # the active player chooses what to attack
    NO_ATTACK_TARGET = "no_attack_target"
    ATTACK_ROLL = "attack_roll"
    ATTACK_ENDS = "attack_ends"
    END_PHASE = "end_phase"
    HAND_LIMIT = "hand_limit"  # the active player discards loot cards
    NEXT_TURN = "next_turn"
    NOTHING = "nothing"


@dataclass(slots=True)
class TurnFlags:
    loot_plays_used: int = 0
    loot_plays_allowed: int = 1
    attacks_used: int = 0
    forced_attack_slot: int | None = None
    forced_attack_card: CardRef | None = None
    forced_attack_entry_id: str | None = None
    forced_deck_attacks: int = 0
    optional_deck_attacks: int = 0
    purchases_used: int = 0
    died_this_turn: bool = False
    # Ability-granted loot plays by player, cleared each turn.
    extra_loot_plays: Dict[str, int] = field(default_factory=dict)

    additional_attacks: int = 0
    finalized_attack_rolls: dict[PlayerId, int] = field(default_factory=dict)

    @property
    def attack_used(self) -> bool:
        return self.attacks_used > 0 and self.additional_attacks == 0

    @attack_used.setter
    def attack_used(self, used: bool) -> None:
        self.attacks_used = int(used)

    @property
    def purchase_used(self) -> bool:
        return self.purchases_used > 0

    @purchase_used.setter
    def purchase_used(self, used: bool) -> None:
        self.purchases_used = int(used)

    def grant_attack(self) -> None:
        self.additional_attacks += 1

    def spend_attack(self) -> None:
        if self.additional_attacks:
            self.additional_attacks -= 1
        else:
            self.attacks_used += 1

    def next_attack_roll_ordinal(self, roller: PlayerId) -> int:
        """Return the ordinal the roller's next finalized attack roll will get."""
        return self.finalized_attack_rolls.get(roller, 0) + 1

    def record_attack_roll(self, roller: PlayerId) -> int:
        ordinal = self.finalized_attack_rolls.get(roller, 0) + 1
        self.finalized_attack_rolls[roller] = ordinal
        return ordinal

    def reset(self) -> None:
        self.finalized_attack_rolls.clear()
        self.additional_attacks = 0
        self.loot_plays_used = 0
        self.loot_plays_allowed = 1
        self.attack_used = False
        self.forced_attack_slot = None
        self.forced_attack_card = None
        self.forced_attack_entry_id = None
        self.forced_deck_attacks = 0
        self.optional_deck_attacks = 0
        self.purchase_used = False
        self.died_this_turn = False
        self.extra_loot_plays = {}
