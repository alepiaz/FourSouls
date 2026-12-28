from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .refs import CardRef

if TYPE_CHECKING:
    from .abilities import AbilityDefinition


@dataclass(slots=True)
class MonsterInPlay:
    """Runtime state for a monster occupying a monster slot."""

    card_ref: CardRef
    base_hp: int
    current_hp: int
    evade: int  # minimum roll value needed to hit
    has_soul: bool
    reward_coin: int = 0
    attack: int = 1  # damage dealt to attacker on miss
    reward_loot: int = 0  # loot cards drawn by attacker on kill (e.g. Spider)
    reward_treasure: int = (
        0  # treasure cards drawn by attacker on kill (e.g. Headless Horseman)
    )
    prevent_damage: int = 0  # damage shield; consumed before HP loss; resets at EndTurn
    is_boss: bool = False
    is_event: bool = False
    abilities: tuple[AbilityDefinition, ...] = ()
    zone_entry_id: str | None = None
    evade_bonus: int = 0
    attack_bonus: int = 0
    prevent_damage_instances: int = 0
    reward_coin_roll: bool = False
    # Each number is a shield that prevents up to that much of one damage instance.
    capped_shields: list[int] = field(default_factory=list)

    def is_alive(self) -> bool:
        return self.current_hp > 0

    def take_damage(self, amount: int) -> int:
        """Return damage remaining after prevention."""
        if amount <= 0:
            return 0
        if self.prevent_damage_instances:
            self.prevent_damage_instances -= 1
            return 0
        absorbed = min(self.prevent_damage, amount)
        self.prevent_damage = max(0, self.prevent_damage - amount)
        dealt = amount - absorbed
        self.current_hp = max(0, self.current_hp - dealt)
        return dealt
