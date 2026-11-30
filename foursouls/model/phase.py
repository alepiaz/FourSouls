from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Dict

from .refs import CardRef


class Phase(enum.Enum):
    START = "START"
    ACTION = "ACTION"
    END = "END"


@dataclass(slots=True)
class TurnFlags:
    loot_plays_used: int = 0
    loot_plays_allowed: int = 1
    attack_used: bool = False
    forced_attack_slot: int | None = None
    forced_attack_card: CardRef | None = None
    forced_attack_entry_id: str | None = None
    forced_deck_attacks: int = 0
    optional_deck_attacks: int = 0
    purchase_used: bool = False
    died_this_turn: bool = False
    # Off-turn extra loot plays granted to non-active players (e.g. opponent taps
    # their character on your turn).  Keyed by PlayerId (str); cleared each turn.
    extra_loot_plays: Dict[str, int] = field(default_factory=dict)

    additional_attacks: int = 0

    def grant_attack(self) -> None:
        if self.attack_used:
            self.attack_used = False
        else:
            self.additional_attacks += 1

    def spend_attack(self) -> None:
        if self.additional_attacks:
            self.additional_attacks -= 1
        else:
            self.attack_used = True

    def reset(self) -> None:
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
