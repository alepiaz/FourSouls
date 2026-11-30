from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from foursouls.cards.monsters import get_monster_def, make_monster_in_play
from foursouls.cards.validation import validate_card_ref
from foursouls.engine.dice import DiceSequence, attack_roll_is_live, place_roll
from foursouls.engine.events import (
    CombatEntered,
    CombatRollResult,
    DamageDealt,
    DamageWouldBeDealt,
    DeathPenaltyPaid,
    EffectFizzled,
    EventEntered,
    GameWon,
    MonsterDeathWouldOccur,
    MonsterDied,
    MonsterEnteredActiveSlot,
    PlayerDied,
    RewardDrawShortfall,
    SoulGranted,
    TreasureWouldBeAcquired,
)
from foursouls.model.abilities import AbilityContext
from foursouls.model.combat_state import CombatState
from foursouls.model.refs import CardRef
from foursouls.model.rolls import RollCategory
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.model.target import MonsterTarget, SoulTarget
from foursouls.rulesets.common.effects import CombatMissDamageEffect
from foursouls.rulesets.common.items import acquire_treasure
from foursouls.rulesets.common.resources import draw_cards, gain_cents, lose_cents

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.model.game_state import GameState
    from foursouls.model.monster_in_play import MonsterInPlay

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

    game.event_dispatcher.register_source(
        source, monster.abilities, game.state.active_player_id
    )


def unregister_monster_abilities(game: Game, monster) -> None:
    """Remove subscriptions and durations for one monster incarnation."""
    zone_entry_id = monster.zone_entry_id
    if zone_entry_id is None:
        return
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
    from foursouls.rulesets.common.effects import EventCardEffect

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
            previous.current_hp = previous.base_hp
            previous.prevent_damage = 0
            previous.evade_bonus = 0
            previous.attack_bonus = 0
        game.zones.monster_slots.cover(slot_index, monster)
    else:
        game.zones.monster_slots.set(slot_index, monster)

    activate_monster_in_slot(game, slot_index, monster)

    if monster.is_event:
        defn = get_monster_def(card_ref.card_id)
        inner = (
            defn.event_effect(game) if defn.event_effect is not None else _NoOpEffect()
        )
        wrapped = EventCardEffect(
            card_ref=card_ref,
            slot_index=slot_index,
            inner=inner,
            monster_slots=game.zones.monster_slots,
            monster_discard=game.zones.monster_discard,
            on_uncover=lambda uncovered: activate_monster_in_slot(
                game,
                slot_index,
                uncovered,
            ),
            on_vacant=game.pending_monster_refills.add,
            on_remove=lambda: unregister_monster_abilities(game, monster),
        )
        card_name = str(card_ref.card_id or "event")
        game.log.append(
            EventEntered(
                slot_index=slot_index,
                card_ref=card_ref,
                card_name=card_name,
            )
        )
        game.push_to_stack(
            controller_id=game.state.active_player_id,
            metadata=StackMetadata(
                StackKind.MONSTER_EVENT,
                StackSourceKind.MONSTER,
                card_ref,
                zone_entry_id=monster.zone_entry_id,
                ability_id="event",
            ),
            effect=wrapped,
            label=card_name,
            context=AbilityContext(
                f"{monster.zone_entry_id}:event",
                game.zone_identities.active_source(card_ref, zone="monster_slot"),
                game.state.active_player_id,
                ability_id="event",
            ),
        )


def has_monster_refill_supply(game: Game) -> bool:
    """Check for a card that can stay in a vacant monster slot."""
    zones = game.zones
    if zones is None:
        return False
    return any(
        not get_monster_def(
            ref.card_id, allow_synthetic_cards=game.allow_synthetic_cards
        ).is_event
        for pile in (zones.monster_deck, zones.monster_discard)
        for ref in reversed(pile.cards)
    )


def refill_vacant_monster_slot(game: Game, slot_index: int) -> bool:
    """Draw at most one card into an actually vacant slot using normal placement.

    Empty supply is a no-op. Event replacements enter the stack normally;
    never resolve them inline. R24 can reuse this operation after death holds.
    """
    zones = game.zones
    if zones is None or zones.monster_slots.is_occupied(slot_index):
        return False
    source = zones.draw_source("monster", game.rng)
    for ref in source.candidates(1):
        validate_card_ref(
            ref,
            "monster",
            location="monster_deck refill",
            allow_synthetic_cards=game.allow_synthetic_cards,
        )
    # An event-only supply can otherwise keep recycling without filling a slot.
    if not has_monster_refill_supply(game):
        return False
    drawn = source.draw()
    if drawn.shortfall:
        return False
    place_monster_card(game, slot_index, drawn.cards[0])
    return True


def service_pending_monster_refills(game: Game) -> None:
    """Service only recorded vacancies once at a completed stack boundary."""
    due = sorted(game.pending_monster_refills)
    game.pending_monster_refills.clear()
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
    """Place the already revealed card; events end the attack without combat."""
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
    if not monster.is_event:
        enter_combat(game, slot_index, from_deck=True)
    else:
        game.priority.reset_to(game.state.active_player_id)


def enter_combat(game: Game, slot_index: int, *, from_deck: bool = False) -> None:
    """
    Declare an attack against the monster in slot_index.

    Preconditions (caller must have validated via legal_commands):
    - game.zones is not None
    - slot is occupied
    - attack_used is False
    - game.combat is None

    Post-conditions:
    - attack_used = True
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
            monster_evade=monster.evade,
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
        game.attack_target_pending = True
    elif game.combat is not None:
        if attack_roll_is_live(game, game.combat):
            resolve_roll(game)
        else:
            game.combat.is_active = False
            game.combat = None


def apply_combat_roll(game: Game, combat: CombatState, roll: int) -> None:
    """Consume a finalized attack roll through the existing combat path."""
    monster = game.zones.monster_slots.get(combat.defender_slot)
    assert monster is not None, f"Monster slot {combat.defender_slot} is empty"

    attacker = game.state.get_player(combat.attacker_id)
    combat.last_combat_roll = roll

    effective_evade = monster.evade + monster.evade_bonus
    is_hit = roll >= effective_evade

    if is_hit:
        attack_stat = attacker.attack + attacker.attack_bonus
        if attack_stat > 0:
            game.push_to_stack(
                controller_id=combat.attacker_id,
                metadata=StackMetadata(StackKind.COMBAT_DAMAGE, StackSourceKind.RULES),
                effect=CombatHitDamageEffect(game, combat, attack_stat, roll),
                label="CombatHitDamage",
            )
    else:
        proposed_damage = monster.attack + monster.attack_bonus
        would_deal = DamageWouldBeDealt(
            source_player_id=None,
            source_monster_slot=combat.defender_slot,
            target_player_id=combat.attacker_id,
            target_monster_slot=None,
            amount=proposed_damage,
            reason="combat_miss",
            roll=roll,
            source_card_ref=monster.card_ref,
        )
        game.log.append(would_deal)
        damage = game.replacements.apply_damage(would_deal, game).amount
        if damage > 0:
            game.push_to_stack(
                controller_id=combat.attacker_id,
                metadata=StackMetadata(
                    StackKind.COMBAT_DAMAGE,
                    StackSourceKind.MONSTER,
                    monster.card_ref,
                    zone_entry_id=monster.zone_entry_id,
                ),
                effect=CombatMissDamageEffect(
                    attacker_id=combat.attacker_id,
                    amount=damage,
                    combat=game.combat,
                ),
                label="CombatMissDamage",
            )
        attack_stat = damage

    game.emit(
        CombatRollResult(
            attacker_id=combat.attacker_id,
            defender_slot=combat.defender_slot,
            roll=roll,
            evade=effective_evade,
            is_hit=is_hit,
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

    def validate(self, ctx: GameState) -> bool:
        return ctx is self.game.state and attack_roll_is_live(self.game, self.combat)

    def apply(self, _ctx: GameState) -> None:
        zones = self.game.zones
        assert zones is not None
        monster = zones.monster_slots.get(self.combat.defender_slot)
        assert monster is not None
        _commit_combat_hit(self.game, self.combat, monster, self.amount, self.roll)
        check_combat_defender_death(self.game, kill_roll=self.roll)


def _commit_combat_hit(
    game: Game,
    combat: CombatState,
    monster: MonsterInPlay,
    proposed_damage: int,
    roll: int,
) -> None:
    """Apply replacement and emit only committed positive hit damage."""
    would_deal = DamageWouldBeDealt(
        source_player_id=combat.attacker_id,
        source_monster_slot=None,
        target_player_id=None,
        target_monster_slot=combat.defender_slot,
        amount=proposed_damage,
        reason="combat_hit",
        roll=roll,
        target_card_ref=monster.card_ref,
    )
    game.log.append(would_deal)
    damage = game.replacements.apply_damage(would_deal, game).amount
    if damage > 0:
        monster.take_damage(damage)
        game.emit(
            DamageDealt(
                source_player_id=combat.attacker_id,
                source_monster_slot=None,
                target_player_id=None,
                target_monster_slot=combat.defender_slot,
                amount=damage,
                reason="combat_hit",
                damage_type="combat",
                target_card_ref=monster.card_ref,
                target_zone_entry_id=monster.zone_entry_id,
            )
        )
        game.activate_next_trigger()


def _prevent_monster_death(
    game: Game,
    slot_index: int,
    *,
    kill_roll: int = 0,
) -> bool:
    monster = game.zones.monster_slots.get(slot_index)
    if monster is None:
        return False

    event = MonsterDeathWouldOccur(
        attacker_id=(
            game.combat.attacker_id
            if game.combat is not None
            else game.state.active_player_id
        ),
        slot_index=slot_index,
        card_ref=monster.card_ref,
        monster_name=str(monster.card_ref.card_id or "unknown"),
        kill_roll=kill_roll,
    )
    game.log.append(event)
    return game.replacements.apply_monster_death(event, game).prevented


def check_combat_defender_death(game: Game, *, kill_roll: int = 0) -> bool:
    """
    If there is active combat and the defender's HP has reached zero, resolve
    its death (including declarative death replacements).

    Returns True  → monster death was resolved; game.combat is now None.
    Returns False → monster is still alive, or death was prevented by a trigger.

    Safe to call from any damage path (roll, loot, item, AoE).  Idempotent
    when combat is not active or the monster is still healthy.
    """
    if game.combat is None or not game.combat.is_active or game.zones is None:
        return False

    monster = game.zones.monster_slots.get(game.combat.defender_slot)
    if monster is None or monster.is_alive():
        return False

    if not _prevent_monster_death(
        game,
        game.combat.defender_slot,
        kill_roll=kill_roll,
    ):
        resolve_monster_death(game, kill_roll=kill_roll)
        return True

    return False


def _do_resolve_monster_death(
    game: Game, slot_index: int, attacker_id: object, kill_roll: int
) -> None:
    """
    Shared core for monster-death resolution.

    Handles rewards, slot refill, death events, and win-condition checks.
    Called by both resolve_monster_death (combat path) and
    resolve_monster_death_out_of_combat (loot/ability path).
    Does NOT clear game.combat or reset priority — callers handle that.
    """
    assert game.zones is not None
    game.sync_monster_abilities()

    dead_monster = game.zones.monster_slots.get(slot_index)
    assert dead_monster is not None

    monster_name = str(dead_monster.card_ref.card_id or "unknown")

    # Check incoming rewards and the possible refill before moving the dead
    # monster or granting rewards. Normal setup has already validated them.
    loot = game.zones.draw_source("loot", game.rng)
    treasure = game.zones.draw_source("treasure", game.rng)
    for source, category, count in (
        (loot, "loot", dead_monster.reward_loot),
        (treasure, "treasure", dead_monster.reward_treasure),
    ):
        for ref in source.candidates(count):
            validate_card_ref(
                ref,
                category,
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

    # A defeated physical card has one destination: discard OR soul area.
    # Keep the existing reward timing; R24.3 owns staged death resolution.
    if not dead_monster.has_soul:
        game.zones.monster_discard.add(dead_monster.card_ref)
    uncovered = game.zones.monster_slots.remove_top(slot_index)

    attacker = game.state.get_player(attacker_id)  # type: ignore[arg-type]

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
    game.activate_next_trigger()

    gain_cents(
        game.state,
        attacker.player_id,
        dead_monster.reward_coin,
        "monster_kill",
        game.log.append,
        game=game,
    )

    if dead_monster.reward_loot > 0:
        drawn = draw_cards(
            loot,
            dead_monster.reward_loot,
            attacker.player_id,
            "monster_kill_loot",
            attacker.hand.append,
            game.log.append,
            game=game,
        )
        if drawn.shortfall:
            game.log.append(
                RewardDrawShortfall(
                    player_id=attacker_id,
                    source_card_ref=dead_monster.card_ref,
                    deck="loot",
                    requested=dead_monster.reward_loot,
                    drawn=len(drawn.cards),
                )
            )

    # Grant treasure reward (e.g. Headless Horseman: draw 1 treasure on kill).
    if dead_monster.reward_treasure > 0:
        acquisition = TreasureWouldBeAcquired(
            attacker.player_id, dead_monster.reward_treasure, "monster_kill_treasure"
        )
        count = game.replacements.apply_amount(acquisition, game).amount
        drawn = draw_cards(
            treasure,
            count,
            attacker.player_id,
            "monster_kill_treasure",
            lambda card: acquire_treasure(game, attacker.player_id, card),
            game.log.append,
            game=game,
        )
        if drawn.shortfall:
            game.log.append(
                RewardDrawShortfall(
                    player_id=attacker_id,
                    source_card_ref=dead_monster.card_ref,
                    deck="treasure",
                    requested=dead_monster.reward_treasure,
                    drawn=len(drawn.cards),
                )
            )

    unregister_monster_abilities(game, dead_monster)

    # Grant soul if the monster carries one.
    if dead_monster.has_soul:
        attacker.souls.append(dead_monster.card_ref)
        game.register_play_card("soul", SoulTarget(attacker_id, dead_monster.card_ref))
        game.log.append(
            SoulGranted(
                player_id=attacker_id,  # type: ignore[arg-type]
                card_ref=dead_monster.card_ref,
                card_name=monster_name,
            )
        )

    if uncovered is not None:
        activate_monster_in_slot(game, slot_index, uncovered)
    else:
        refill_vacant_monster_slot(game, slot_index)

    # Check win condition
    if len(attacker.souls) >= SOULS_TO_WIN:
        game.log.append(
            GameWon(
                player_id=attacker_id,  # type: ignore[arg-type]
                soul_count=len(attacker.souls),
            )
        )
        game.game_over = True


def resolve_monster_death(game: Game, *, kill_roll: int | None = None) -> None:
    """
    Clean up after a monster's hp reaches 0 during active combat.

    - Discard non-soul monsters; soul-bearing refs go to the soul area only.
    - Clear the slot.
    - Refill the slot from the monster deck (make_monster_in_play on the drawn ref).
    - If the deck is empty, leave the slot empty.
    - Grant cent reward to attacker and log CoinsGained (always fired, even if 0).
    - Grant soul to attacker and log SoulGranted if monster has_soul.
    - End combat (game.combat = None).
    - Log MonsterDied.
    - Reset priority to the attacker.
    - Check for game win and emit GameWon if threshold reached.
    """
    assert game.combat is not None
    assert game.zones is not None

    combat = game.combat
    _do_resolve_monster_death(
        game,
        combat.defender_slot,
        combat.attacker_id,
        combat.last_combat_roll if kill_roll is None else kill_roll,
    )
    # Signal any pending CombatMissDamageEffect on the stack to fizzle (R14.1).
    game.combat.is_active = False
    game.combat = None
    game.priority.reset_to(combat.attacker_id)


def resolve_monster_death_out_of_combat(game: Game, slot_index: int) -> None:
    """
    Resolve a monster death that occurred outside of active combat
    (e.g. via loot card damage, item AoE, event effects).

    Per the Four Souls rules, the active player always receives rewards when
    a monster dies, regardless of who dealt the killing blow.
    Priority is NOT reset here — the game_loop handles that after all deaths
    in the batch are processed.
    """
    assert game.zones is not None
    _do_resolve_monster_death(game, slot_index, game.state.active_player_id, 0)


def check_all_monster_deaths_out_of_combat(game: Game) -> None:
    """
    Scan all monster slots for any monster at 0 HP and process their deaths.

    Called after any effect resolves that could damage monsters outside of
    active combat (e.g. Bomb!, item AoE).  Skips the active combat defender
    slot when combat is in progress — that path is handled by
    check_combat_defender_death.
    """
    if game.zones is None:
        return

    # Snapshot the indices first; slots may be refilled during iteration.
    dead_slots = [
        idx
        for idx in game.zones.monster_slots.filled_indices()
        if (
            # Skip the active combat defender — handled by check_combat_defender_death
            (game.combat is None or idx != game.combat.defender_slot)
            and (m := game.zones.monster_slots.get(idx)) is not None
            and not m.is_event
            and not m.is_alive()
        )
    ]

    for idx in dead_slots:
        # Re-check: the slot may have been refilled by an earlier death in this loop.
        monster = game.zones.monster_slots.get(idx)
        if (
            monster is not None
            and not monster.is_event
            and not monster.is_alive()
            and not _prevent_monster_death(game, idx, kill_roll=0)
        ):
            resolve_monster_death_out_of_combat(game, idx)


def resolve_player_death(game: Game) -> None:
    """
    Clean up after the attacking player's hp reaches 0.

    - Log PlayerDied.
    - Apply the four-step death penalty:
        1. Destroy 1 non-eternal item (first in player.items, if any).
        2. Discard 1 loot card from hand (first in hand, if any).
        3. Lose 1¢ (floor 0).
        4. Deactivate (untap) all ↷ items.
    - Log DeathPenaltyPaid.
    - End combat (game.combat = None); the monster survives in place.
    - Reset priority to the (now dead) attacker so the turn can still end.
    - attack_used stays True: the attack was spent.
    - Turn continues; the player must issue EndTurn explicitly.
    """
    assert game.combat is not None
    assert game.zones is not None

    combat = game.combat
    attacker_id = combat.attacker_id
    slot_index = combat.defender_slot

    monster = game.zones.monster_slots.get(slot_index)
    monster_name = (
        str(monster.card_ref.card_id or "unknown") if monster is not None else "unknown"
    )

    game.log.append(
        PlayerDied(
            player_id=attacker_id,
            slot_index=slot_index,
            monster_name=monster_name,
        )
    )

    player = game.state.get_player(attacker_id)

    # 1. Destroy 1 non-eternal item (first non-eternal entry in player.items).
    item_destroyed = None
    destroyable = [i for i in player.items if not i.eternal]
    if destroyable:
        item_to_destroy = destroyable[0]
        player.items.remove(item_to_destroy)
        game.retire_play_card(item_to_destroy.card_ref, "item")
        item_destroyed = item_to_destroy.card_ref
        game.zones.treasure_discard.add(item_destroyed)

    # 2. Discard 1 loot card from hand
    loot_discarded = None
    if player.hand:
        loot_discarded = player.hand.pop(0)
        game.zones.loot_discard.add(loot_discarded)

    # 3. Lose 1¢
    cents_lost = lose_cents(game, player.player_id, 1, "death_penalty")

    # 4. Deactivate (untap) all ↷ items
    items_deactivated = 0
    if player.character is not None and player.character.is_tapped:
        player.character.untap()
        items_deactivated += 1

    game.log.append(
        DeathPenaltyPaid(
            player_id=attacker_id,
            item_destroyed=item_destroyed,
            loot_discarded=loot_discarded,
            cents_lost=cents_lost,
            items_deactivated=items_deactivated,
        )
    )

    game.state.turn_flags.died_this_turn = True
    game.combat = None

    # Preserve the legacy death-drain policy until R24.3. Physical event
    # wrappers must clean up too. Any resulting vacancy is serviced once
    # by Game.step after death cleanup, not during this drain.
    if attacker_id == game.state.active_player_id:
        while not game.stack.empty():
            item = game.stack.pop()
            if isinstance(item.effect, DiceSequence):
                item.effect.cancel(game, "active_player_death")
            from foursouls.rulesets.common.effects import (
                EventCardEffect,
                PlayLootEffect,
            )

            if isinstance(item.effect, (PlayLootEffect, EventCardEffect)):
                item.effect.discard()
            game.log.append(
                EffectFizzled(
                    stack_id=item.stack_id,
                    reason="active_player_death",
                    label=item.label,
                )
            )
        from foursouls.rulesets.common.turn import force_end_turn

        force_end_turn(game)

    game.priority.reset_to(attacker_id)


def check_combat_attacker_death(game: Game) -> bool:
    """
    After a CombatMissDamageEffect resolves, check whether the attacker
    has been reduced to 0 HP and trigger player death if so.

    Called from game_loop after every stack item resolution (R14.1).
    Safe to call when combat is None or already inactive.
    """
    if game.combat is None or not game.combat.is_active:
        return False
    attacker = game.state.get_player(game.combat.attacker_id)
    if not attacker.is_alive() and not game.state.turn_flags.died_this_turn:
        resolve_player_death(game)
        return True
    return False
