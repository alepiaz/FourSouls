"""Effective characteristics of a monster in its current incarnation."""

from collections.abc import Iterator

from foursouls.model.abilities import ModifyMonsterStatsStaticEffect
from foursouls.model.monster_in_play import MonsterInPlay


def _modifiers(monster: MonsterInPlay) -> Iterator[ModifyMonsterStatsStaticEffect]:
    for ability in monster.abilities:
        for effect in ability.effects:
            if isinstance(effect, ModifyMonsterStatsStaticEffect):
                yield effect


def monster_max_hp(monster: MonsterInPlay) -> int:
    return monster.base_hp + sum(effect.max_hp_delta for effect in _modifiers(monster))


def monster_attack(monster: MonsterInPlay) -> int:
    return (
        monster.attack
        + monster.attack_bonus
        + sum(effect.attack_delta for effect in _modifiers(monster))
    )


def monster_evasion(monster: MonsterInPlay) -> int:
    return (
        monster.evade
        + monster.evade_bonus
        + sum(effect.evade_delta for effect in _modifiers(monster))
    )
