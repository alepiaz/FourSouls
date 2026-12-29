"""Read-only projection of the current attack for viewers.

The projection reuses the authoritative combat roll query and damage proposals.
It never stacks, rolls or registers anything, so observing a game leaves its
state, RNG and log untouched.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from foursouls.engine.controlled_effects import damage_cap
from foursouls.engine.dice import attack_roll_is_live, counted_value
from foursouls.engine.monster_stats import arena_evasion_delta, monster_evasion
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, PlayerId
from foursouls.model.rolls import RollCategory, RollView
from foursouls.rulesets.common.combat import (
    CombatHitDamageEffect,
    attack_roll_outcome,
)
from foursouls.rulesets.common.effects import CombatMissDamageEffect, replacement_use

if TYPE_CHECKING:
    from foursouls.engine.events import DamageWouldBeDealt
    from foursouls.engine.game_loop import Game
    from foursouls.model.abilities import AbilityInstance
    from foursouls.model.combat_state import CombatState
    from foursouls.model.monster_in_play import MonsterInPlay


@dataclass(frozen=True, slots=True)
class DamageShield:
    """A public shield, cap or replacement applicable to the expected damage.

    ``kind`` is one of ``whole_damage_shield`` (``amount`` instances),
    ``capped_shield`` (up to ``amount`` of one instance), ``prevent`` (the whole
    amount), ``prevent_on_roll`` (``amount`` is the
    die face), ``modify`` (``amount`` is the delta), ``damage_cap`` and
    ``shield`` (``amount`` is the prevention pool).
    """

    kind: str
    amount: int = 0
    source: CardRef | None = None
    zone_entry_id: str | None = None


@dataclass(frozen=True, slots=True)
class CombatPreview:
    attacker_id: PlayerId
    defender_slot: int
    monster_ref: CardRef
    zone_entry_id: str | None
    required_roll: int
    roll: int | None = None
    roll_stack_id: int | None = None
    is_hit: bool | None = None
    damage: int = 0
    shields: tuple[DamageShield, ...] = ()
    # The damage recipient: a player, or ``None`` for the attacked monster.
    recipient_player: PlayerId | None = None
    # True once the roll is final and its damage waits on the stack.
    finalized: bool = False


def combat_preview(
    game: Game, *, counted: bool = False, face: int | None = None
) -> CombatPreview | None:
    """Project the live attack from the current die and characteristics.

    With ``counted`` a waiting die has the bonuses that it gets when it is final.
    With ``face`` it is projected as if it showed that face.
    """
    combat, zones = game.combat, game.zones
    if combat is None or zones is None or not attack_roll_is_live(game, combat):
        return None
    monster = zones.monster_slots.get(combat.defender_slot)
    if monster is None:
        return None
    arena_delta = arena_evasion_delta(zones.monster_slots.slots)
    preview = CombatPreview(
        combat.attacker_id,
        combat.defender_slot,
        monster.card_ref,
        monster.zone_entry_id,
        monster_evasion(monster, arena_delta=arena_delta),
    )
    damage = _stacked_damage(game, combat)
    if damage is not None:
        if damage.required_roll is not None:
            # A final roll keeps the evasion it was compared with.
            preview = replace(preview, required_roll=damage.required_roll)
        return _with_damage(game, monster, preview, damage, finalized=True)
    die = _attack_die(game, combat)
    if die is None:
        return preview
    if face is not None:
        die = replace(die, value=face)
    if counted:
        die = replace(die, value=counted_value(game, die))
    return _with_roll(game, combat, monster, die, preview, arena_delta)


def _stacked_damage(
    game: Game, combat: CombatState
) -> CombatHitDamageEffect | CombatMissDamageEffect | None:
    """Return this attack's finalized damage while it waits or resolves."""
    for item in (*game.resolving_items(), *game.stack.items()):
        effect = getattr(item.effect, "damage", item.effect)
        if (
            isinstance(effect, (CombatHitDamageEffect, CombatMissDamageEffect))
            and effect.combat is combat
        ):
            return effect
    return None


def _attack_die(game: Game, combat: CombatState) -> RollView | None:
    dice = [
        die
        for die in game.pending_rolls()
        if die.category is RollCategory.ATTACK and die.roller == combat.attacker_id
    ]
    return dice[-1] if dice else None


def _with_roll(
    game: Game,
    combat: CombatState,
    monster: MonsterInPlay,
    die: RollView,
    preview: CombatPreview,
    arena_delta: int,
) -> CombatPreview:
    attacker = game.state.get_player(combat.attacker_id)
    outcome = attack_roll_outcome(
        attacker,
        monster,
        die.value,
        ordinal=game.state.turn_flags.next_attack_roll_ordinal(combat.attacker_id),
        arena_delta=arena_delta,
    )
    effect = (
        CombatHitDamageEffect(game, combat, outcome.attack_stat, die.value)
        if outcome.is_hit
        else CombatMissDamageEffect(game, combat, outcome.attack_stat, die.value)
    )
    preview = replace(
        preview, required_roll=outcome.required_roll, roll_stack_id=die.stack_id
    )
    return _with_damage(game, monster, preview, effect, finalized=False)


def _with_damage(
    game: Game,
    monster: MonsterInPlay,
    preview: CombatPreview,
    effect: CombatHitDamageEffect | CombatMissDamageEffect,
    *,
    finalized: bool,
) -> CombatPreview:
    """Describe the damage the attack's proposal would deal before replacement."""
    proposal = effect.damage_proposal()
    target = proposal.target_player_id
    recipient = monster if target is None else game.state.get_player(target)
    damage = max(0, proposal.amount)
    return replace(
        preview,
        roll=effect.roll,
        is_hit=target is None,
        damage=damage,
        shields=damage_shields(game, proposal, recipient) if damage else (),
        recipient_player=target,
        finalized=finalized,
    )


def damage_shields(
    game: Game,
    proposal: DamageWouldBeDealt,
    recipient: PlayerState | MonsterInPlay,
) -> tuple[DamageShield, ...]:
    """List what could change ``proposal`` before or as it is committed."""
    shields = []
    if recipient.prevent_damage_instances:
        shields.append(
            DamageShield("whole_damage_shield", recipient.prevent_damage_instances)
        )
    shields.extend(
        DamageShield("capped_shield", limit) for limit in recipient.capped_shields
    )
    shields.extend(
        shield
        for ability in game.replacements.applicable_damage_replacements(proposal, game)
        if (shield := _replacement_shield(ability)) is not None
    )
    cap = damage_cap(recipient) if isinstance(recipient, PlayerState) else 0
    if cap:
        shields.append(DamageShield("damage_cap", cap))
    if recipient.prevent_damage:
        shields.append(DamageShield("shield", recipient.prevent_damage))
    return tuple(shields)


def _replacement_shield(ability: AbilityInstance) -> DamageShield | None:
    use = replacement_use(ability)
    if use is None:
        return None
    return DamageShield(use.kind, use.amount, use.source, ability.source.zone_entry_id)
