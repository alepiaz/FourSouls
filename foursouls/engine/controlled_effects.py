"""Live modifiers supplied by a player's controlled items."""

from collections.abc import Iterator
from typing import TypeVar

from foursouls.cards.loot import item_abilities
from foursouls.model.abilities import LimitDamageTakenEffect, ModifyAttackRollEffect
from foursouls.model.player_state import PlayerState

Effect = TypeVar("Effect", LimitDamageTakenEffect, ModifyAttackRollEffect)


def _effects(player: PlayerState, effect_type: type[Effect]) -> Iterator[Effect]:
    for item in player.items:
        if item.card_ref.card_id is not None:
            for ability in item_abilities(item.card_ref.card_id):
                yield from (
                    effect
                    for effect in ability.effects
                    if isinstance(effect, effect_type)
                )


def attack_roll_modifier(player: PlayerState) -> int:
    return sum(effect.amount for effect in _effects(player, ModifyAttackRollEffect))


def damage_cap(player: PlayerState) -> int:
    caps = [effect.maximum for effect in _effects(player, LimitDamageTakenEffect)]
    if player.damage_cap > 0:
        caps.append(player.damage_cap)
    return min(caps, default=0)
