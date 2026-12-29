"""Read-only projections of what the offered answers of a decision lead to.

Like the combat preview, they reuse the queries of the engine. They never stack,
roll or register anything, so observing a game leaves its state untouched.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from foursouls.cards.monsters import make_monster_in_play
from foursouls.engine.controlled_effects import damage_cap
from foursouls.engine.dice import RollControl, changed_value, counted_value
from foursouls.engine.events import (
    CombatRollResult,
    DamageUse,
    Event,
    MonsterDied,
    RollFinalized,
)
from foursouls.engine.monster_stats import (
    arena_evasion_delta,
    monster_attack,
    monster_evasion,
    monster_max_hp,
)
from foursouls.engine.replacement import (
    DamageReplacementSequence,
    WholeDamageShield,
    damage_recipient,
    shield_candidates,
)
from foursouls.model.abilities import RollEqualsCondition, RollInCondition
from foursouls.model.decisions import DecisionKind, PendingDecision
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, PlayerId
from foursouls.model.rolls import RollOperation, RollView
from foursouls.model.target import ReplacementOrderTarget, RollTarget
from foursouls.rulesets.common.combat_preview import combat_preview
from foursouls.rulesets.common.effects import replacement_use

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.model.abilities import AbilityInstance
    from foursouls.model.monster_in_play import MonsterInPlay


@dataclass(frozen=True, slots=True)
class FaceTrigger:
    """A public ability that triggers if a die is final with some face."""

    ability_id: str
    source: CardRef
    controller: PlayerId | None  # None: the ability of a monster
    on_death: bool = False  # it also needs the attacked monster to die


@dataclass(frozen=True, slots=True)
class RollOutcome:
    """A die after a change that is offered."""

    stack_id: int
    before: int
    value: int
    counted: int  # with the bonuses that it gets when it is final
    added: int | None = None  # what the change adds, if it adds something
    triggers: tuple[FaceTrigger, ...] = ()


@dataclass(frozen=True, slots=True)
class DamageOrder:
    """What follows if one effect applies next to some damage.

    ``uses`` has that effect and those that then apply without a question. A die
    among them counts as a failure in ``damage``. ``unused`` were not needed.
    """

    player: PlayerId | None  # None: the monster in ``slot``
    slot: int | None
    uses: tuple[DamageUse, ...]
    unused: tuple[DamageUse, ...]
    damage: int
    asks_again: bool  # then ``damage`` is what is left for the next question
    cap: int = 0  # the most that the recipient takes at a time, if it matters


ChoiceOutcome = RollOutcome | DamageOrder


def choice_outcomes(game: Game, decision: PendingDecision) -> tuple[ChoiceOutcome, ...]:
    """Return one outcome for each candidate, or nothing if they are not known."""
    waiting = game.waiting_sequence()
    if waiting is None or waiting[0].stack_id != decision.stack_id:
        return ()
    sequence = waiting[1]
    if isinstance(sequence, RollControl):
        return _roll_outcomes(game, sequence, decision)
    if decision.kind is DecisionKind.REPLACEMENT_ORDER and isinstance(
        sequence, DamageReplacementSequence
    ):
        return _damage_orders(game, sequence, decision)
    return ()


def _roll_outcomes(
    game: Game, control: RollControl, decision: PendingDecision
) -> tuple[RollOutcome, ...]:
    dice = game.pending_rolls()
    die = next((d for d in dice if d.stack_id == control.target.stack_id), None)
    if die is None:
        return ()
    outcomes = []
    for target in decision.candidates:
        if not isinstance(target, RollTarget) or target.value is None:
            return ()
        value = changed_value(die.value, control.operation, target.value)
        changed = replace(die, value=value)
        counted = counted_value(game, changed)
        added = target.value if control.operation is RollOperation.ADD else None
        triggers = face_triggers(game, changed)
        outcomes.append(
            RollOutcome(die.stack_id, die.value, value, counted, added, triggers)
        )
    return tuple(outcomes)


def triggers_of_rolls(
    game: Game, dice: tuple[RollView, ...]
) -> tuple[tuple[FaceTrigger, ...], ...]:
    return tuple(face_triggers(game, die) for die in dice)


def face_triggers(game: Game, die: RollView) -> tuple[FaceTrigger, ...]:
    """Return the abilities that trigger if ``die`` becomes final as it is.

    A death needs more than the face, so for one only the abilities that name a
    roll count, such as "When this dies on an attack roll of 6".
    """
    found = game.ability_engine.triggered_by(_events_of_a_final_die(game, die), game)
    return tuple(
        FaceTrigger(
            ability.definition.ability_id,
            context.source.card_ref,
            None if context.source.zone == "monster_slot" else context.controller_id,
            isinstance(context.triggering_event, MonsterDied),
        )
        for ability, context in found
        if not isinstance(context.triggering_event, MonsterDied)
        or _names_a_roll(ability)
    )


def _names_a_roll(ability: AbilityInstance) -> bool:
    return any(
        isinstance(condition, (RollEqualsCondition, RollInCondition))
        for condition in ability.definition.conditions
    )


def _events_of_a_final_die(game: Game, die: RollView) -> tuple[Event, ...]:
    """Build the events that the engine emits for a final die, without emitting."""
    face = counted_value(game, die)
    final = RollFinalized(
        die.stack_id,
        die.roller,
        die.controller,
        die.category,
        face,
        cause_stack_id=die.cause_stack_id,
    )
    fight = combat_preview(game, counted=True, face=die.value)
    if fight is None or fight.finalized or fight.roll_stack_id != die.stack_id:
        return (final,)
    attacker, slot, is_hit = fight.attacker_id, fight.defender_slot, bool(fight.is_hit)
    result = CombatRollResult(
        attacker, slot, face, fight.required_roll, is_hit, fight.damage
    )
    if not is_hit or not fight.damage:
        return final, result
    card = fight.monster_ref
    death = MonsterDied(attacker, slot, card, str(card.card_id), False, kill_roll=face)
    return final, result, death


# ── The order of the effects on some damage ─────────────────────────────────


@dataclass(slots=True)
class _Damage:
    """Damage on its way to a recipient, as the pipeline and the commit treat it."""

    amount: int
    cap: int
    pool: int
    waiting: list[DamageUse]
    uses: list[DamageUse] = field(default_factory=list)
    last: list[DamageUse] = field(default_factory=list)  # the pool, at the commit
    was_capped: bool = False

    def apply(self, use: DamageUse) -> None:
        self.uses.append(use)
        self.waiting.remove(use)
        self._hold_the_pool()
        match use.kind:
            case "whole_damage_shield" | "prevent":
                self.amount = 0
            case "modify":
                self.amount = max(0, self.amount + use.amount)
            case "capped_shield":
                self.amount = max(0, self._capped() - use.amount)
            case "shield":
                left = max(0, self._capped() - self.pool)
                self.pool -= self._capped() - left
                self.amount = left

    def _hold_the_pool(self) -> None:
        """Without a capped shield beside it, the pool waits for the commit."""
        if not any(use.kind == "capped_shield" for use in self.waiting):
            self.last += [use for use in self.waiting if use.kind == "shield"]
            self.waiting = [use for use in self.waiting if use.kind != "shield"]

    def _capped(self) -> int:
        if not self.cap or self.amount <= self.cap:
            return self.amount
        self.was_capped = True
        return self.cap

    def dealt(self) -> int:
        return max(0, self._capped() - self.pool)


def _damage_orders(
    game: Game, sequence: DamageReplacementSequence, decision: PendingDecision
) -> tuple[DamageOrder, ...]:
    proposal = sequence.progress.current
    recipient = damage_recipient(proposal, game)
    if recipient is None:
        return ()
    shields = shield_candidates(proposal, game)
    named = [
        _use(game, target.ability_instance_id, shields)
        for target in decision.candidates
        if isinstance(target, ReplacementOrderTarget)
    ]
    offered = [use for use in named if use is not None]
    if len(offered) != len(decision.candidates):
        return ()
    # An equal shield is offered once, and waits after the first is used.
    copies = [
        DamageUse("capped_shield", limit)
        for limit in set(recipient.capped_shields)
        for _ in range(recipient.capped_shields.count(limit) - 1)
    ]
    return tuple(
        _order(
            _Damage(
                proposal.amount,
                _cap(recipient),
                recipient.prevent_damage,
                [*offered, *copies],
            ),
            use,
            proposal.target_player_id,
            proposal.target_monster_slot,
        )
        for use in offered
    )


def _order(
    damage: _Damage,
    chosen: DamageUse,
    player: PlayerId | None,
    slot: int | None,
) -> DamageOrder:
    damage.apply(chosen)
    # The game asks only while different effects wait. One alone applies by itself.
    while damage.amount and len(set(damage.waiting)) == 1:
        damage.apply(damage.waiting[0])
    asks_again = bool(damage.amount and damage.waiting)
    if damage.amount and not asks_again:
        damage.uses += damage.last
        damage.last = []
    rest = () if damage.amount else (*damage.waiting, *damage.last)
    dealt = damage.dealt()
    return DamageOrder(
        player,
        None if player is not None else slot,
        tuple(damage.uses),
        tuple(dict.fromkeys(rest)),
        damage.amount if asks_again else dealt,
        asks_again,
        damage.cap if damage.was_capped else 0,
    )


def _cap(recipient: PlayerState | MonsterInPlay) -> int:
    return damage_cap(recipient) if isinstance(recipient, PlayerState) else 0


def _use(game: Game, key: str, shields: dict) -> DamageUse | None:
    """Describe a candidate as the outcome of the damage would name it."""
    shield = shields.get(key)
    if isinstance(shield, WholeDamageShield):
        return DamageUse("whole_damage_shield", 1)
    if shield is not None:
        return DamageUse("shield" if shield.pooled else "capped_shield", shield.limit)
    ability = game.event_dispatcher.ability_instance(key)
    return replacement_use(ability) if ability is not None else None


# ── The card revealed by an attack on the monster deck ──────────────────────


@dataclass(frozen=True, slots=True)
class RevealedStats:
    """The numbers of a revealed monster, once it is in one of the slots."""

    hp: int
    attack: int
    evasion: tuple[int, ...]  # by slot, because it can cover a card that changes it


def revealed_stats(game: Game) -> RevealedStats | None:
    ref, zones = game.pending_deck_attack, game.zones
    if ref is None or zones is None:
        return None
    monster = make_monster_in_play(
        ref, allow_synthetic_cards=game.allow_synthetic_cards
    )
    if monster.is_event:
        return None
    slots = zones.monster_slots.slots
    evasion = tuple(
        monster_evasion(
            monster,
            arena_delta=arena_evasion_delta([*slots[:i], monster, *slots[i + 1 :]]),
        )
        for i in range(len(slots))
    )
    return RevealedStats(monster_max_hp(monster), monster_attack(monster), evasion)
