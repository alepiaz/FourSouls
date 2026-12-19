from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from foursouls.cards.monsters import get_monster_def, is_curse, make_monster_in_play
from foursouls.cards.treasures import TREASURE_REGISTRY
from foursouls.cards.validation import CardCategory, validate_card_ref
from foursouls.engine.controlled_effects import player_attack
from foursouls.engine.dice import DiceSequence, attack_roll_is_live, place_roll
from foursouls.engine.events import (
    CardsWouldBeDrawn,
    CardWouldBeDestroyed,
    CoinsWouldBeGained,
    CoinsWouldBeLost,
    CombatEntered,
    CombatRollResult,
    DamageWouldBeDealt,
    DeathPenaltyPaid,
    EffectFizzled,
    EventEntered,
    MonsterDeathWouldOccur,
    MonsterDied,
    MonsterEnteredActiveSlot,
    MonsterRewardsGained,
    PlayerDied,
    RewardDrawShortfall,
    SoulGranted,
    TreasureWouldBeAcquired,
)
from foursouls.engine.monster_stats import (
    arena_evasion_delta,
    can_attack_monster,
    monster_attack,
    monster_evasion,
    monster_max_hp,
)
from foursouls.engine.replacement import (
    DamageReplacementResult,
    MonsterDeathProposal,
    resolve_inline_amount,
)
from foursouls.model.abilities import (
    AbilityContext,
    AbilityInstance,
    AbilitySource,
    TapSourceCost,
)
from foursouls.model.combat_state import CombatState
from foursouls.model.decisions import PendingDecision
from foursouls.model.refs import CardRef, PlayerId
from foursouls.model.rolls import PendingRoll, RollCategory
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.model.target import HandCardTarget, ItemTarget, MonsterTarget, SoulTarget
from foursouls.rulesets.common.curses import CURSE_ENTRY
from foursouls.rulesets.common.effects import (
    CombatMissDamageEffect,
    DestroyItemEffect,
    EventCardEffect,
    commit_with_outcome,
    emit_committed_damage,
    replace_damage,
)
from foursouls.rulesets.common.items import acquire_treasure
from foursouls.rulesets.common.resources import commit_coin_loss, draw_cards, gain_cents

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.engine.printed_sequence import PrintedSequence
    from foursouls.model.effects import Effect
    from foursouls.model.game_state import GameState
    from foursouls.model.monster_in_play import MonsterInPlay
    from foursouls.model.player_state import PlayerState

SOULS_TO_WIN = 4


def register_monster_abilities(game: Game, slot_index: int, monster) -> None:
    """Register one face-up monster incarnation with the shared dispatcher."""
    if monster.zone_entry_id is not None and game.zone_identities.is_active(
        monster.zone_entry_id
    ):
        return

    source = game.zone_identities.active_source(
        monster.card_ref,
        zone="monster_slot",
    )
    if source is not None:
        monster.zone_entry_id = source.zone_entry_id
        return

    source = game.zone_identities.enter(
        monster.card_ref,
        zone="monster_slot",
        target=MonsterTarget(slot_index),
    )
    monster.zone_entry_id = source.zone_entry_id

    abilities = (
        (CURSE_ENTRY,) if is_curse(monster.card_ref.card_id) else monster.abilities
    )
    game.event_dispatcher.register_source(
        source, abilities, game.state.active_player_id
    )


def unregister_monster_abilities(game: Game, monster) -> None:
    """Remove subscriptions and durations for one monster incarnation."""
    zone_entry_id = monster.zone_entry_id
    if zone_entry_id is None:
        return
    if monster.is_event:
        for entry in game.stack.matching(kind=StackKind.MONSTER_EVENT):
            if entry.metadata.zone_entry_id == zone_entry_id:
                game.stack.remove(entry.stack_id)
    game.leave_zone_entry(zone_entry_id)
    monster.zone_entry_id = None


def activate_monster_in_slot(game: Game, slot_index: int, monster) -> None:
    register_monster_abilities(game, slot_index, monster)
    if not monster.is_event:
        game.emit(
            MonsterEnteredActiveSlot(
                slot_index=slot_index,
                card_ref=monster.card_ref,
            )
        )
        game.activate_next_trigger()


def place_monster_card(
    game: Game, slot_index: int, card_ref: CardRef, *, cover: bool = False
) -> None:
    """
    Place a card into a monster slot.

    For normal monsters: create MonsterInPlay and set the slot.
    For event cards: additionally emit EventEntered and push the triggered
    ability onto the stack, wrapped in EventCardEffect so the slot is cleared
    and the card discarded when the effect resolves.
    """
    validate_card_ref(
        card_ref,
        "monster",
        location=f"monster_slot[{slot_index}]",
        allow_synthetic_cards=game.allow_synthetic_cards,
    )
    monster = make_monster_in_play(
        card_ref, allow_synthetic_cards=game.allow_synthetic_cards
    )
    previous = game.zones.monster_slots.get(slot_index)
    if previous is not None:
        unregister_monster_abilities(game, previous)
    if cover:
        if previous is not None:
            # Covered objects leave play; transient state does not carry over.
            previous.current_hp = monster_max_hp(previous)
            previous.prevent_damage = 0
            previous.prevent_damage_instances = 0
            previous.evade_bonus = 0
            previous.attack_bonus = 0
        game.zones.monster_slots.cover(slot_index, monster)
    else:
        game.zones.monster_slots.set(slot_index, monster)

    activate_monster_in_slot(game, slot_index, monster)

    if monster.is_event:
        defn = get_monster_def(card_ref.card_id)
        card_name = str(card_ref.card_id)
        entered = EventEntered(slot_index, card_ref, card_name)
        if defn.is_curse or (defn.abilities and defn.event_effect is None):
            game.emit(entered)
            game.activate_next_trigger()
            return
        metadata = StackMetadata(
            StackKind.MONSTER_EVENT,
            StackSourceKind.MONSTER,
            card_ref,
            zone_entry_id=monster.zone_entry_id,
            ability_id="event",
        )
        inner = (
            defn.event_effect(game, metadata)
            if defn.event_effect is not None
            else _NoOpEffect()
        )
        wrapped = wrap_monster_event_ability(game, slot_index, inner)
        game.log.append(entered)
        game.push_to_stack(
            controller_id=game.state.active_player_id,
            metadata=metadata,
            effect=wrapped,
            label=card_name,
            context=AbilityContext(
                f"{monster.zone_entry_id}:event",
                game.zone_identities.active_source(card_ref, zone="monster_slot"),
                game.state.active_player_id,
                ability_id="event",
            ),
        )


def wrap_monster_event_ability(
    game: Game, slot_index: int, inner: Effect | PrintedSequence
) -> EventCardEffect:
    zones = game.zones
    if zones is None:
        raise RuntimeError("event abilities require monster zones")
    monster = zones.monster_slots.get(slot_index)
    if monster is None:
        raise RuntimeError("event ability requires a live source")
    entry_id = monster.zone_entry_id
    curse = is_curse(monster.card_ref.card_id)

    def ready_to_discard() -> bool:
        # A resolved curse can leave the slot for its new controller.
        if curse and monster is not zones.monster_slots.get(slot_index):
            return False
        return not any(
            item.metadata.zone_entry_id == entry_id
            for item in game.stack.matching(kind=StackKind.MONSTER_EVENT)
        )

    return EventCardEffect(
        card_ref=monster.card_ref,
        slot_index=slot_index,
        inner=inner,
        monster_slots=zones.monster_slots,
        monster_discard=zones.monster_discard,
        on_uncover=lambda uncovered: activate_monster_in_slot(
            game, slot_index, uncovered
        ),
        on_vacant=game.pending_monster_refills.add,
        on_remove=lambda: unregister_monster_abilities(game, monster),
        ready_to_discard=ready_to_discard,
    )


def has_monster_refill_supply(game: Game) -> bool:
    """Check for a card that can fill a slot or move to a curse controller."""
    zones = game.zones
    if zones is None:
        return False
    for pile in (zones.monster_deck, zones.monster_discard):
        for ref in reversed(pile.cards):
            definition = get_monster_def(
                ref.card_id, allow_synthetic_cards=game.allow_synthetic_cards
            )
            # Process curses in the current deck without keeping an
            # event-only refill alive by recycling canceled curses.
            if not definition.is_event or (
                pile is zones.monster_deck and definition.is_curse
            ):
                return True
    return False


def refill_vacant_monster_slot(game: Game, slot_index: int) -> bool:
    """Draw at most one card into an actually vacant slot using normal placement.

    Empty supply is a no-op. Event replacements enter the stack normally;
    never resolve them inline. R24 can reuse this operation after death holds.
    """
    zones = game.zones
    if (
        zones is None
        or zones.monster_slots.is_occupied(slot_index)
        or any(
            isinstance(frame, MonsterDeathFrame) and frame.slot_index == slot_index
            for frame in game.death_frames
        )
    ):
        return False
    source = zones.draw_source("monster", game.rng)
    for ref in source.candidates(1):
        validate_card_ref(
            ref,
            "monster",
            location="monster_deck refill",
            allow_synthetic_cards=game.allow_synthetic_cards,
        )
    # Ordinary events alone can keep recycling without filling a slot.
    if not has_monster_refill_supply(game):
        return False
    drawn = source.draw()
    if drawn.shortfall:
        return False
    place_monster_card(game, slot_index, drawn.cards[0])
    return True


def service_pending_monster_refills(game: Game) -> None:
    """Service only recorded vacancies once at a completed stack boundary.

    A vacancy recorded while a monster death is in progress belongs to the
    innermost such death and waits for its final step ("Refill monster slots,
    if applicable"), after its rewards and its soul or discard move;
    `_finish_monster_death` services it.
    """
    if any(isinstance(frame, MonsterDeathFrame) for frame in game.death_frames):
        return
    _refill_recorded(game, game.pending_monster_refills)


def _refill_recorded(game: Game, recorded: set[int] | frozenset[int]) -> None:
    due = sorted(recorded)
    game.pending_monster_refills.difference_update(due)
    for slot_index in due:
        refill_vacant_monster_slot(game, slot_index)


class _NoOpEffect:
    """Fallback effect for event cards with no defined effect."""

    def validate(self, ctx) -> bool:  # noqa: ARG002
        return True

    def apply(self, ctx) -> None:
        pass


def reveal_deck_attack(game: Game) -> None:
    """Consume the appropriate attack allowance and reveal the top card."""
    zones = game.zones
    if zones is None:
        return
    source = zones.draw_source("monster", game.rng)
    for ref in source.candidates(1):
        validate_card_ref(
            ref,
            "monster",
            location="monster_deck reveal",
            allow_synthetic_cards=game.allow_synthetic_cards,
        )
    drawn = source.draw()
    if drawn.shortfall:
        return
    flags = game.state.turn_flags
    if flags.forced_deck_attacks:
        flags.forced_deck_attacks -= 1
    elif flags.optional_deck_attacks:
        flags.optional_deck_attacks -= 1
    else:
        flags.spend_attack()
    game.pending_deck_attack = drawn.cards[0]


def place_revealed_monster(game: Game, slot_index: int) -> None:
    """Place the already revealed card; ineligible cards end the attack without combat."""
    ref = game.pending_deck_attack
    assert ref is not None
    validate_card_ref(
        ref,
        "monster",
        location="pending_deck_attack",
        allow_synthetic_cards=game.allow_synthetic_cards,
    )
    game.pending_deck_attack = None
    place_monster_card(game, slot_index, ref, cover=True)
    monster = game.zones.monster_slots.get(slot_index)
    attacker = game.state.get_player(game.state.active_player_id)
    if monster is not None and can_attack_monster(attacker, monster):
        enter_combat(game, slot_index, from_deck=True)
    else:
        game.priority.reset_to(game.state.active_player_id)


def enter_combat(game: Game, slot_index: int, *, from_deck: bool = False) -> None:
    """
    Declare an attack against the monster in slot_index.

    Preconditions (caller must have validated via legal_commands):
    - game.zones is not None
    - slot is occupied
    - the chosen attack is legal
    - game.combat is None

    Post-conditions:
    - the relevant attack allowance is consumed
    - game.combat is a fresh CombatState for this attacker/slot
    - CombatEntered event is logged
    - priority resets to the active player
    """
    assert game.zones is not None
    monster = game.zones.monster_slots.get(slot_index)
    assert monster is not None, f"Monster slot {slot_index} is empty"

    attacker_id = game.state.active_player_id
    if not from_deck:
        flags = game.state.turn_flags
        if (
            flags.forced_attack_slot == slot_index
            and flags.forced_attack_card == monster.card_ref
            and (
                flags.forced_attack_entry_id is None
                or flags.forced_attack_entry_id == monster.zone_entry_id
            )
        ):
            flags.forced_attack_slot = None
            flags.forced_attack_card = None
            flags.forced_attack_entry_id = None
        else:
            flags.spend_attack()

    game.combat = CombatState(
        attacker_id=attacker_id,
        defender_slot=slot_index,
        monster_ref=monster.card_ref,
        from_deck=from_deck,
        defender_entry_id=game.monster_target(slot_index).zone_entry_id,
    )

    monster_name = str(monster.card_ref.card_id or "unknown")
    game.log.append(
        CombatEntered(
            attacker_id=attacker_id,
            defender_slot=slot_index,
            monster_id=monster.card_ref.card_id,
            monster_name=monster_name,
            monster_hp=monster.current_hp,
            monster_evade=monster_evasion(
                monster, arena_delta=arena_evasion_delta(game.zones.monster_slots.slots)
            ),
        )
    )
    game.priority.reset_to(attacker_id)


def resolve_roll(game: Game) -> None:
    """Generate the initial face and give the attacker priority over the die."""
    assert game.combat is not None and game.combat.is_active
    assert game.zones is not None
    combat = game.combat
    if not attack_roll_is_live(game, combat):
        raise ValueError("attack roll requires the original live defender")
    target = game.monster_target(combat.defender_slot)
    source = game.zone_identities.active_source(target.card_ref, zone="monster_slot")
    assert source is not None
    place_roll(
        game,
        AbilityContext(
            f"{target.zone_entry_id}:attack",
            source,
            combat.attacker_id,
            source_target=target,
            roller_id=combat.attacker_id,
        ),
        roller=combat.attacker_id,
        category=RollCategory.ATTACK,
        combat=combat,
    )


def advance_combat(game: Game) -> None:
    if game.attack_declared:
        game.attack_declared = False
        from foursouls.rulesets.common.legality import attack_targets

        targets, _ = attack_targets(game)
        game.attack_target_pending = bool(targets)
    elif game.combat is not None:
        if attack_roll_is_live(game, game.combat):
            resolve_roll(game)
        else:
            end_combat(game, game.combat)


def end_combat(game: Game, combat: CombatState) -> None:
    if game.combat is not combat:
        return
    combat.is_active = False
    game.combat = None
    for item in game.stack.items():
        effect = item.effect
        if (
            not isinstance(
                effect, (DiceSequence, CombatHitDamageEffect, CombatMissDamageEffect)
            )
            or effect.combat is not combat
        ):
            continue
        game.stack.remove(item.stack_id)
        if isinstance(effect, DiceSequence):
            effect.cancel(game, "combat_ended")
        game.log.append(EffectFizzled(item.stack_id, "combat_ended", item.label))


@dataclass(frozen=True, slots=True)
class AttackRollOutcome:
    required_roll: int
    is_hit: bool
    attack_stat: int


def attack_roll_outcome(
    attacker: PlayerState,
    defender: MonsterInPlay,
    roll: int,
    *,
    ordinal: int | None = None,
    arena_delta: int = 0,
) -> AttackRollOutcome:
    """Evaluate the current roll and stats before damage replacement."""
    required_roll = monster_evasion(defender, arena_delta=arena_delta)
    is_hit = roll >= required_roll
    attack = (
        player_attack(attacker, attack_roll_ordinal=ordinal)
        if is_hit
        else monster_attack(defender)
    )
    return AttackRollOutcome(required_roll, is_hit, attack)


def apply_combat_roll(game: Game, combat: CombatState, roll: int) -> None:
    """Consume a finalized attack roll through the existing combat path."""
    zones = game.zones
    if zones is None:
        raise RuntimeError("Combat requires initialized zones")
    monster = zones.monster_slots.get(combat.defender_slot)
    assert monster is not None, f"Monster slot {combat.defender_slot} is empty"

    attacker = game.state.get_player(combat.attacker_id)
    combat.last_combat_roll = roll

    ordinal = game.state.turn_flags.record_attack_roll(combat.attacker_id)
    outcome = attack_roll_outcome(
        attacker,
        monster,
        roll,
        ordinal=ordinal,
        arena_delta=arena_evasion_delta(zones.monster_slots.slots),
    )

    attack_stat = outcome.attack_stat
    if outcome.is_hit:
        if attack_stat > 0:
            game.push_to_stack(
                controller_id=combat.attacker_id,
                metadata=StackMetadata(StackKind.COMBAT_DAMAGE, StackSourceKind.RULES),
                effect=CombatHitDamageEffect(
                    game, combat, attack_stat, roll, outcome.required_roll
                ),
                label="CombatHitDamage",
            )
    else:
        if attack_stat > 0:
            game.push_to_stack(
                controller_id=combat.attacker_id,
                metadata=StackMetadata(
                    StackKind.COMBAT_DAMAGE,
                    StackSourceKind.MONSTER,
                    monster.card_ref,
                    zone_entry_id=monster.zone_entry_id,
                ),
                effect=CombatMissDamageEffect(
                    game=game,
                    combat=combat,
                    amount=attack_stat,
                    roll=roll,
                    required_roll=outcome.required_roll,
                ),
                label="CombatMissDamage",
            )

    game.emit(
        CombatRollResult(
            attacker_id=combat.attacker_id,
            defender_slot=combat.defender_slot,
            roll=roll,
            evade=outcome.required_roll,
            is_hit=outcome.is_hit,
            attack_stat=attack_stat,
        )
    )
    game.activate_next_trigger()

    game.priority.reset_to(combat.attacker_id)


@dataclass(frozen=True, slots=True)
class CombatHitDamageEffect:
    game: Game
    combat: CombatState
    amount: int
    roll: int
    # The evasion the finalized roll was compared with.
    required_roll: int | None = None

    def validate(self, ctx: GameState) -> bool:
        return ctx is self.game.state and attack_roll_is_live(self.game, self.combat)

    def apply(self, ctx: GameState) -> None:
        proposal = self.damage_proposal()
        self.commit_damage(ctx, proposal, replace_damage(self.game, proposal))

    def damage_proposal(self) -> DamageWouldBeDealt:
        return DamageWouldBeDealt(
            source_player_id=self.combat.attacker_id,
            source_monster_slot=None,
            target_player_id=None,
            target_monster_slot=self.combat.defender_slot,
            amount=self.amount,
            reason="combat_hit",
            roll=self.roll,
            target_card_ref=self.combat.monster_ref,
        )

    def commit_damage(
        self,
        ctx: GameState,
        proposal: DamageWouldBeDealt,
        replaced: DamageReplacementResult,
    ) -> None:
        if not self.validate(ctx):
            return
        zones = self.game.zones
        monster = zones.monster_slots.get(self.combat.defender_slot) if zones else None
        if monster is None:
            raise RuntimeError("Validated hit damage is missing its defender")
        dealt = commit_with_outcome(
            self.game,
            proposal,
            replaced,
            monster,
            monster.take_damage,
            target_zone_entry_id=monster.zone_entry_id,
        )
        emit_committed_damage(
            self.game, proposal, dealt, target_zone_entry_id=monster.zone_entry_id
        )
        if dealt > 0:
            self.game.activate_next_trigger()


@dataclass(frozen=True, slots=True)
class MonsterDeathEffect:
    game: Game
    target: MonsterTarget
    recipient_id: PlayerId
    kill_roll: int
    combat: CombatState | None

    def validate(self, ctx: GameState) -> bool:
        zones = self.game.zones
        monster = zones.monster_slots.get(self.target.slot_index) if zones else None
        return (
            ctx is self.game.state
            and monster is not None
            and not monster.is_alive()
            and self.target.matches(monster)
        )

    def apply(self, ctx: GameState) -> None:
        if not self.validate(ctx):
            return
        _begin_monster_death(
            self.game, self.target.slot_index, self.recipient_id, self.kill_roll
        )
        if self.combat is not None:
            end_combat(self.game, self.combat)

    def cancel(self, ctx: GameState) -> None:
        zones = self.game.zones
        if zones is None or not self.validate(ctx):
            return
        monster = zones.monster_slots.get(self.target.slot_index)
        if monster is not None:
            monster.current_hp = 1


def _queue_monster_death(
    game: Game,
    slot_index: int,
    kill_roll: int,
    combat: CombatState | None,
    resume: Callable[[], None],
) -> bool:
    target = game.monster_target(slot_index)
    if any(
        entry.metadata.zone_entry_id == target.zone_entry_id
        for entry in game.stack.matching(kind=StackKind.DEATH)
    ):
        return False
    recipient = combat.attacker_id if combat else game.state.active_player_id
    if target.card_ref is None:
        return False
    event = MonsterDeathWouldOccur(
        attacker_id=game.combat.attacker_id if game.combat is not None else recipient,
        slot_index=slot_index,
        card_ref=target.card_ref,
        monster_name=str(target.card_ref.card_id or "unknown"),
        kill_roll=kill_roll,
    )
    game.log.append(event)
    paused = False

    def commit(amount: int) -> None:
        if amount:
            game.push_to_stack(
                controller_id=recipient,
                metadata=StackMetadata(
                    StackKind.DEATH,
                    StackSourceKind.MONSTER,
                    target.card_ref,
                    zone_entry_id=target.zone_entry_id,
                ),
                effect=MonsterDeathEffect(game, target, recipient, kill_roll, combat),
                label="MonsterDeath",
            )
        if paused:
            resume()

    resolve_inline_amount(game, MonsterDeathProposal(event), recipient, commit)
    paused = game.inline_replacement is not None
    return paused


@dataclass(slots=True)
class MonsterDeathFrame:
    slot_index: int
    monster: MonsterInPlay
    recipient_id: PlayerId
    prior_entries: frozenset[int]
    reward_listeners: tuple[AbilityInstance, ...]
    rewards_committed: bool = False
    reward_multiplier: int = 1
    reward_source: AbilitySource | None = None
    reward_roll: PendingRoll | None = None
    # Vacancies already recorded when this death began belong to an outer death
    # or to the resolution boundary, not to this death's refill step.
    prior_refills: frozenset[int] = frozenset()


@dataclass(frozen=True, slots=True)
class DoubleHeldMonsterRewards:
    game: Game
    card_ref: CardRef

    def _frame(self) -> MonsterDeathFrame | None:
        return next(
            (
                frame
                for frame in reversed(self.game.death_frames)
                if isinstance(frame, MonsterDeathFrame)
                and frame.monster.card_ref == self.card_ref
                and not frame.rewards_committed
            ),
            None,
        )

    def validate(self, ctx: GameState) -> bool:
        return ctx is self.game.state and self._frame() is not None

    def apply(self, ctx: GameState) -> None:
        frame = self._frame()
        if frame is not None:
            frame.reward_multiplier *= 2


@dataclass(slots=True)
class PlayerDeathFrame:
    player_id: PlayerId
    prior_entries: frozenset[int]
    decision: PendingDecision | None = None
    item: ItemTarget | None = None
    loot: HandCardTarget | None = None
    item_selected: bool = False
    loot_selected: bool = False

    def select(self, target: ItemTarget | HandCardTarget) -> None:
        self.decision = None
        if isinstance(target, ItemTarget):
            self.item = target
            self.item_selected = True
        else:
            self.loot = target
            self.loot_selected = True


def _validate_monster_death_draws(
    game: Game, slot_index: int, dead_monster: MonsterInPlay
) -> None:
    # Check incoming rewards and the possible refill before moving the dead
    # monster or granting rewards. Normal setup has already validated them.
    assert game.zones is not None
    loot_category: CardCategory = "loot"
    treasure_category: CardCategory = "treasure"
    loot = game.zones.draw_source("loot", game.rng)
    treasure = game.zones.draw_source("treasure", game.rng)
    for source, category, count in (
        (loot, loot_category, dead_monster.reward_loot),
        (treasure, treasure_category, dead_monster.reward_treasure),
    ):
        for ref in source.candidates(count):
            validate_card_ref(
                ref,
                cast(CardCategory, category),
                location=f"{category}_deck monster reward",
                allow_synthetic_cards=game.allow_synthetic_cards,
            )
    if not game.zones.monster_slots.covered[slot_index]:
        for ref in game.zones.draw_source("monster", game.rng).candidates(1):
            validate_card_ref(
                ref,
                "monster",
                location="monster_deck refill",
                allow_synthetic_cards=game.allow_synthetic_cards,
            )


def _begin_monster_death(
    game: Game, slot_index: int, attacker_id: PlayerId, kill_roll: int
) -> None:
    """Hold a defeated monster and capture its death listeners."""
    assert game.zones is not None
    game.sync_monster_abilities()

    dead_monster = game.zones.monster_slots.get(slot_index)
    assert dead_monster is not None

    monster_name = str(dead_monster.card_ref.card_id or "unknown")

    _validate_monster_death_draws(game, slot_index, dead_monster)

    if not game.zones.can_hold(dead_monster.card_ref):
        raise ValueError("Defeated monster already has a held location")
    reward_source = (
        game.zone_identities.active_source(dead_monster.card_ref, zone="monster_slot")
        if dead_monster.reward_coin_roll
        else None
    )
    game.zones.monster_slots.clear(slot_index)
    game.zones.hold_detached(dead_monster.card_ref, "monster")
    game.death_frames.append(
        MonsterDeathFrame(
            slot_index,
            dead_monster,
            attacker_id,
            frozenset(entry.stack_id for entry in game.stack.items()),
            tuple(
                subscription.ability
                for subscription in game.event_dispatcher.subscriptions_for(
                    MonsterRewardsGained
                )
                if subscription.ability.source.zone_entry_id
                == dead_monster.zone_entry_id
            ),
            reward_source=reward_source,
            prior_refills=frozenset(game.pending_monster_refills),
        )
    )
    game.emit(
        MonsterDied(
            attacker_id=attacker_id,  # type: ignore[arg-type]
            slot_index=slot_index,
            card_ref=dead_monster.card_ref,
            monster_name=monster_name,
            reward_coin=dead_monster.reward_coin,
            had_soul=dead_monster.has_soul,
            reward_loot=dead_monster.reward_loot,
            reward_treasure=dead_monster.reward_treasure,
            kill_roll=kill_roll,
        )
    )
    unregister_monster_abilities(game, dead_monster)


def _grant_monster_rewards(game: Game, frame: MonsterDeathFrame) -> None:
    def commit(amount: int) -> None:
        if amount or (frame.monster.reward_coin <= 0 and frame.reward_roll is None):
            gain_cents(
                game.state,
                frame.recipient_id,
                amount,
                "monster_kill",
                game.log.append,
                game=game,
                replacements_applied=True,
            )
        _grant_loot_reward(game, frame)

    rolled = frame.reward_roll.final_value if frame.reward_roll is not None else None
    amount = (frame.monster.reward_coin + (rolled or 0)) * frame.reward_multiplier
    if amount > 0:
        resolve_inline_amount(
            game,
            CoinsWouldBeGained(frame.recipient_id, amount, "monster_kill"),
            frame.recipient_id,
            commit,
        )
    else:
        commit(amount)


def _grant_loot_reward(game: Game, frame: MonsterDeathFrame) -> None:
    if game.zones is None:
        raise RuntimeError("Held monster has no game zones")
    attacker_id = frame.recipient_id
    attacker = game.state.get_player(attacker_id)
    requested = frame.monster.reward_loot * frame.reward_multiplier
    source = "monster_kill_loot"

    def commit(amount: int) -> None:
        drawn = draw_cards(
            loot,
            amount,
            attacker.player_id,
            source,
            attacker.hand.append,
            game.log.append,
            game=game,
            replacements_applied=True,
        )
        if drawn.shortfall:
            game.log.append(
                RewardDrawShortfall(
                    player_id=attacker_id,
                    source_card_ref=frame.monster.card_ref,
                    deck="loot",
                    requested=amount,
                    drawn=len(drawn.cards),
                )
            )
        _grant_treasure_reward(game, frame)

    if requested > 0:
        loot = game.zones.draw_source("loot", game.rng)
        resolve_inline_amount(
            game, CardsWouldBeDrawn(attacker_id, requested, source), attacker_id, commit
        )
    else:
        _grant_treasure_reward(game, frame)


def _grant_treasure_reward(game: Game, frame: MonsterDeathFrame) -> None:
    if game.zones is None:
        raise RuntimeError("Held monster has no game zones")
    requested = frame.monster.reward_treasure * frame.reward_multiplier
    if requested <= 0:
        _emit_monster_rewards(game, frame)
        return
    attacker_id = frame.recipient_id
    source = "monster_kill_treasure"
    treasure = game.zones.draw_source("treasure", game.rng)

    def commit(amount: int) -> None:
        drawn = draw_cards(
            treasure,
            amount,
            attacker_id,
            source,
            lambda card: acquire_treasure(game, attacker_id, card),
            game.log.append,
        )
        if drawn.shortfall:
            game.log.append(
                RewardDrawShortfall(
                    player_id=attacker_id,
                    source_card_ref=frame.monster.card_ref,
                    deck="treasure",
                    requested=amount,
                    drawn=len(drawn.cards),
                )
            )
        _emit_monster_rewards(game, frame)

    def acquire(amount: int) -> None:
        resolve_inline_amount(
            game, CardsWouldBeDrawn(attacker_id, amount, source), attacker_id, commit
        )

    resolve_inline_amount(
        game,
        TreasureWouldBeAcquired(attacker_id, requested, source),
        attacker_id,
        acquire,
    )


def _emit_monster_rewards(game: Game, frame: MonsterDeathFrame) -> None:
    dispatcher = game.event_dispatcher
    subscriptions = [
        dispatcher.subscribe(MonsterRewardsGained, ability)
        for ability in frame.reward_listeners
    ]
    try:
        game.emit(
            MonsterRewardsGained(
                frame.recipient_id, frame.slot_index, frame.monster.card_ref
            )
        )
    finally:
        for subscription in subscriptions:
            dispatcher.unsubscribe(subscription.subscription_id)


def _finish_monster_death(game: Game, frame: MonsterDeathFrame) -> None:
    zones = game.zones
    if zones is None:
        raise RuntimeError("Held monster has no game zones")
    dead_monster = frame.monster
    attacker_id = frame.recipient_id
    attacker = game.state.get_player(attacker_id)
    slot_index = frame.slot_index
    monster_name = str(dead_monster.card_ref.card_id or "unknown")
    if not dead_monster.has_soul:
        zones.move_held(dead_monster.card_ref.instance_id, "discard", game.rng)
    if dead_monster.has_soul:
        zones.holding.pop(dead_monster.card_ref.instance_id)
        attacker.souls.append(dead_monster.card_ref)
        game.register_play_card("soul", SoulTarget(attacker_id, dead_monster.card_ref))
        game.log.append(
            SoulGranted(
                player_id=attacker_id,  # type: ignore[arg-type]
                card_ref=dead_monster.card_ref,
                card_name=monster_name,
            )
        )

    if zones.monster_slots.get(slot_index) is None:
        uncovered = zones.monster_slots.remove_top(slot_index)
        if uncovered is not None:
            activate_monster_in_slot(game, slot_index, uncovered)
        else:
            refill_vacant_monster_slot(game, slot_index)
    # Final death step: vacancies recorded during this death refill now. With
    # no monster death left open, every recorded vacancy is due.
    if any(
        isinstance(open_frame, MonsterDeathFrame) for open_frame in game.death_frames
    ):
        _refill_recorded(game, game.pending_monster_refills - frame.prior_refills)
    else:
        service_pending_monster_refills(game)


def advance_death_frames(game: Game) -> None:
    """Resume a death once the stack work from its current stage is done."""
    for _ in range(2 * len(game.death_frames)):
        frame = game.death_frames[-1]
        if game.pending_decision is not None or any(
            item.stack_id not in frame.prior_entries
            for item in (*game.stack.items(), *game.resolving_items())
        ):
            return
        _advance_death_frame(game, frame)
        if game.game_over or game.inline_replacement is not None:
            return
        game.activate_next_trigger()
        if not game.death_frames:
            return


def _advance_death_frame(
    game: Game, frame: MonsterDeathFrame | PlayerDeathFrame
) -> None:
    if isinstance(frame, PlayerDeathFrame):
        if _select_death_penalty_cards(game, frame):
            game.death_frames.pop()
            _pay_player_death_penalty(game, frame)
    elif frame.reward_source is not None and frame.reward_roll is None:
        source = frame.reward_source
        frame.reward_roll = place_roll(
            game,
            AbilityContext(
                f"{source.zone_entry_id}:reward",
                source,
                frame.recipient_id,
                roller_id=frame.recipient_id,
            ),
            roller=frame.recipient_id,
            category=RollCategory.NON_ATTACK,
        )
    elif not frame.rewards_committed:
        frame.rewards_committed = True
        _grant_monster_rewards(game, frame)
    else:
        game.death_frames.pop()
        _finish_monster_death(game, frame)
        game.check_soul_victory()


def _is_defeated_monster(monster: MonsterInPlay | None) -> bool:
    return monster is not None and not monster.is_event and not monster.is_alive()


def _out_of_combat_deaths(game: Game) -> Iterator[tuple[int, int, CombatState | None]]:
    if game.zones is None:
        return

    # Snapshot the indices first; slots may be refilled during iteration.
    dead_slots = [
        idx
        for idx in game.zones.monster_slots.filled_indices()
        if (
            (game.combat is None or idx != game.combat.defender_slot)
            and _is_defeated_monster(game.zones.monster_slots.get(idx))
        )
    ]

    for idx in dead_slots:
        # Re-check: the slot may have been refilled by an earlier death in this loop.
        if _is_defeated_monster(game.zones.monster_slots.get(idx)):
            yield idx, 0, None


def _queue_death_candidates(
    game: Game,
    candidates: Iterator[tuple[int, int, CombatState | None]],
    finish: Callable[[], None],
) -> None:
    def advance() -> None:
        for slot_index, kill_roll, combat in candidates:
            if _queue_monster_death(game, slot_index, kill_roll, combat, advance):
                return
        finish()

    advance()


def check_all_monster_deaths_out_of_combat(game: Game) -> None:
    _queue_death_candidates(game, _out_of_combat_deaths(game), lambda: None)


def queue_pending_monster_deaths(
    game: Game, kill_roll: int, finish: Callable[[], None]
) -> None:
    def candidates():
        combat = game.combat
        if combat is not None and combat.is_active and game.zones is not None:
            defender = game.zones.monster_slots.get(combat.defender_slot)
            if defender is not None and not defender.is_alive():
                yield combat.defender_slot, kill_roll, combat
        yield from _out_of_combat_deaths(game)

    _queue_death_candidates(game, candidates(), finish)


def _deactivate_death_penalty_objects(player: PlayerState) -> int:
    count = 0
    if player.character is not None and not player.character.is_tapped:
        player.character.tap()
        count += 1
    for item in player.items:
        card_id = item.card_ref.card_id
        definition = TREASURE_REGISTRY.get(card_id) if card_id is not None else None
        if (
            definition is not None
            and not item.is_tapped
            and any(
                isinstance(cost, TapSourceCost)
                for ability in definition.activation_options()
                for cost in ability.costs
            )
        ):
            item.tap()
            count += 1
    return count


def _begin_player_death(
    game: Game, player_id: PlayerId, combat: CombatState | None
) -> None:
    assert game.zones is not None
    slot_index = combat.defender_slot if combat is not None else None
    monster = (
        game.zones.monster_slots.get(slot_index) if slot_index is not None else None
    )
    monster_name = str(monster.card_ref.card_id) if monster is not None else "unknown"
    game.state.get_player(player_id).death_resolved = True
    if combat is not None:
        end_combat(game, combat)
    if player_id == game.state.active_player_id:
        game.end_declared = False
        game.attack_declared = False
        game.attack_target_pending = False
        game.state.turn_flags.died_this_turn = True
        game.active_death_cleanup_pending = True
    game.death_frames.append(
        PlayerDeathFrame(
            player_id,
            frozenset(
                item.stack_id for item in (*game.stack.items(), *game.resolving_items())
            ),
        )
    )
    game.emit(PlayerDied(player_id, slot_index, monster_name))


def _open_penalty_choice(
    game: Game,
    frame: PlayerDeathFrame,
    candidates: tuple[ItemTarget, ...] | tuple[HandCardTarget, ...],
) -> None:
    source_id = f"death:{game.state.turn_number}:{frame.player_id}"
    context = AbilityContext(
        source_id,
        AbilitySource(candidates[0].card_ref, "death_penalty", source_id),
        frame.player_id,
        ability_id="death_penalty",
        active_player_id=game.state.active_player_id,
        decision_owner_id=frame.player_id,
    )
    frame.decision = game.ability_engine.death_penalty_decision(context, candidates)


def _select_death_penalty_cards(game: Game, frame: PlayerDeathFrame) -> bool:
    player = game.state.get_player(frame.player_id)
    if not frame.item_selected:
        items = tuple(
            game.register_play_card("item", ItemTarget(frame.player_id, item.card_ref))
            for item in player.items
            if not item.eternal
        )
        if len(items) > 1:
            _open_penalty_choice(game, frame, items)
            return False
        frame.item = items[0] if items else None
        frame.item_selected = True
    if not frame.loot_selected:
        hand = tuple(HandCardTarget(frame.player_id, ref) for ref in player.hand)
        if len(hand) > 1:
            _open_penalty_choice(game, frame, hand)
            return False
        frame.loot = hand[0] if hand else None
        frame.loot_selected = True
    return True


def _pay_player_death_penalty(game: Game, frame: PlayerDeathFrame) -> None:
    if frame.item is None:
        _finish_player_death_penalty(game, frame, None)
        return
    zones = game.zones
    if zones is None:
        raise RuntimeError("Player death requires game zones")
    card_ref = frame.item.card_ref
    operation = DestroyItemEffect(
        frame.player_id,
        card_ref,
        zones.treasure_discard,
        zones=zones,
        target=frame.item,
        zone_identities=game.zone_identities,
        on_remove=lambda ref: game.retire_play_card(ref, "item"),
    )

    def commit(amount: int) -> None:
        destroyed = None
        if amount and operation.validate(game.state):
            operation.apply(game.state)
            destroyed = card_ref
        _finish_player_death_penalty(game, frame, destroyed)

    resolve_inline_amount(game, CardWouldBeDestroyed(card_ref), frame.player_id, commit)


def _finish_player_death_penalty(
    game: Game, frame: PlayerDeathFrame, item_destroyed: CardRef | None
) -> None:
    zones = game.zones
    if zones is None:
        raise RuntimeError("Player death requires game zones")
    player_id = frame.player_id
    player = game.state.get_player(player_id)

    loot_discarded = frame.loot.card_ref if frame.loot is not None else None
    if loot_discarded is not None:
        player.hand.remove(loot_discarded)
        zones.loot_discard.add(loot_discarded)

    def commit(amount: int) -> None:
        cents_lost = commit_coin_loss(game, player_id, amount, "death_penalty")
        items_deactivated = _deactivate_death_penalty_objects(player)
        game.emit(
            DeathPenaltyPaid(
                player_id=player_id,
                item_destroyed=item_destroyed,
                loot_discarded=loot_discarded,
                cents_lost=cents_lost,
                items_deactivated=items_deactivated,
            )
        )

    resolve_inline_amount(
        game, CoinsWouldBeLost(player_id, 1, "death_penalty"), player_id, commit
    )


@dataclass(frozen=True, slots=True)
class PlayerDeathEffect:
    game: Game
    player_id: PlayerId
    combat: CombatState | None

    def validate(self, ctx: GameState) -> bool:
        player = ctx.get_player(self.player_id)
        return not player.is_alive() and not player.death_resolved

    def apply(self, ctx: GameState) -> None:
        if self.validate(ctx):
            _begin_player_death(self.game, self.player_id, self.combat)

    def cancel(self, ctx: GameState) -> None:
        if self.validate(ctx):
            ctx.get_player(self.player_id).hp = 1


def queue_player_deaths(game: Game) -> None:
    pending = {
        item.effect.player_id
        for item in game.stack.matching(kind=StackKind.DEATH)
        if isinstance(item.effect, PlayerDeathEffect)
    }
    for player_id in reversed(game.state.turn_order):
        combat = game.combat
        if combat is not None and combat.attacker_id != player_id:
            combat = None
        death = PlayerDeathEffect(game, player_id, combat)
        if player_id not in pending and death.validate(game.state):
            game.push_to_stack(
                controller_id=game.state.active_player_id,
                effect=death,
                metadata=StackMetadata(StackKind.DEATH, StackSourceKind.RULES),
                label="PlayerDeath",
            )
