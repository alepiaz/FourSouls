from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from foursouls.model.abilities import AbilitySource
from foursouls.model.monster_in_play import MonsterInPlay


@dataclass(frozen=True, slots=True)
class MonsterStatDuration:
    zone_entry_id: str
    monster: MonsterInPlay
    attack_delta: int
    evade_delta: int
    expires_turn: int
    modifier_id: int
    source: AbilitySource | None
    execution_stack_id: int | None


@dataclass(slots=True)
class DurationManager:
    _monster_stats: list[MonsterStatDuration] = field(default_factory=list)

    _next_modifier_id: int = 1

    def register_monster_stats(
        self,
        *,
        zone_entry_id: str,
        monster: MonsterInPlay,
        attack_delta: int,
        evade_delta: int,
        expires_turn: int,
        source: AbilitySource | None = None,
        execution_stack_id: int | None = None,
    ) -> None:
        self._monster_stats.append(
            MonsterStatDuration(
                zone_entry_id=zone_entry_id,
                monster=monster,
                attack_delta=attack_delta,
                evade_delta=evade_delta,
                expires_turn=expires_turn,
                modifier_id=self._next_modifier_id,
                source=source,
                execution_stack_id=execution_stack_id,
            )
        )

        self._next_modifier_id += 1

    def expire_end_of_turn(self, turn_number: int) -> int:
        return self._expire(lambda item: item.expires_turn <= turn_number)

    def expire_zone_entry(self, zone_entry_id: str) -> int:
        return self._expire(lambda item: item.zone_entry_id == zone_entry_id)

    def _expire(self, matches: Callable[[MonsterStatDuration], bool]) -> int:
        remaining = []
        for item in self._monster_stats:
            if matches(item):
                item.monster.attack_bonus -= item.attack_delta
                item.monster.evade_bonus -= item.evade_delta
            else:
                remaining.append(item)
        expired = len(self._monster_stats) - len(remaining)
        self._monster_stats = remaining
        return expired

    def modifiers_for(
        self, zone_entry_id: str | None
    ) -> tuple[MonsterStatDuration, ...]:
        return tuple(
            item for item in self._monster_stats if item.zone_entry_id == zone_entry_id
        )

    def active_count(self) -> int:
        return len(self._monster_stats)
