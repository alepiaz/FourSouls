from __future__ import annotations

from typing import TYPE_CHECKING

from foursouls.engine.events import (
    ActivePlayerChanged,
    CardDiscarded,
    CharacterActivated,
    PhaseChanged,
    TurnEnded,
    TurnEnding,
    TurnStarted,
)
from foursouls.model.target import CharacterTarget
from foursouls.model.phase import Phase
from foursouls.rulesets.common.effects import DrawLoot1Effect, GrantExtraLootPlayEffect
from foursouls.rulesets.common.items import fire_on_start_of_turn
from foursouls.model.stack_metadata import (
    ActivationMode,
    StackKind,
    StackMetadata,
    StackSourceKind,
)

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game


def enter_start_phase(game: Game) -> None:
    """
    Transition into START phase for the current active player:
      - set phase = START
      - untap the active player's character (recharge)
      - emit TurnStarted
      - push Loot1 (draw 1 loot) onto the stack

    Requires game.zones to be initialised.
    """
    assert game.zones is not None, "enter_start_phase requires game.zones to be set up"
    game.state.phase = Phase.START
    active_id = game.state.active_player_id

    # Recharge: untap character and start_of_turn items at the start of the active player's turn
    player = game.state.get_player(active_id)
    if player.character is not None:
        player.character.untap()
    for item in player.items:
        if item.is_tapped and item.recharge_on == "start_of_turn":
            item.untap()

    game.emit(
        TurnStarted(
            turn_number=game.state.turn_number,
            player_id=active_id,
        )
    )

    # Fire on_start_of_turn hooks (e.g. The Curse auto-discard)
    fire_on_start_of_turn(game)

    effect = DrawLoot1Effect(
        player_id=active_id,
        loot_deck=game.zones.draw_source("loot", game.rng),
        log=game.log,
        game=game,
    )
    game.push_to_stack(
        controller_id=active_id,
        metadata=StackMetadata(StackKind.SYSTEM, StackSourceKind.RULES),
        effect=effect,
        label="Loot1",
    )
    game.activate_next_trigger()


def on_activate_character_ability(game: Game) -> None:
    """
    Pay the tap cost, log the activation, push GrantExtraLootPlay onto the
    stack, and give priority to the active player.

    The acting player is whoever currently holds priority (may differ from
    the active player when used as a response).  The extra loot play is
    granted to the acting player — their character, their benefit.
    """
    active_id = game.state.active_player_id
    acting_id = game.priority.current()
    character = game.state.get_player(acting_id).character
    source_target = game.register_play_card(
        "character", CharacterTarget(acting_id, character.card_ref)
    )
    character_source = game.zone_identities.active_source(
        character.card_ref, zone="character"
    )
    assert character_source is not None
    context = game.capture_activation(
        character_source,
        controller=acting_id,
        target=source_target,
        beneficiary=acting_id,
    )
    character.tap()
    effect = GrantExtraLootPlayEffect(player_id=acting_id)
    game.push_to_stack(
        controller_id=context.controller_id,
        metadata=StackMetadata(
            StackKind.ACTIVATED_ABILITY,
            StackSourceKind.CHARACTER,
            character.card_ref,
            zone_entry_id=context.source.zone_entry_id,
            ability_id=context.ability_id,
            ability_instance_id=context.ability_instance_id,
            activation_mode=ActivationMode.TAP,
        ),
        effect=effect,
        context=context,
        label="GrantExtraLootPlay",
    )
    game.emit(
        CharacterActivated(
            player_id=acting_id,
            source="character:tap_ability",
        )
    )
    game.activate_next_trigger()
    game.priority.reset_to(active_id)


def on_all_passed_empty_stack(game: Game) -> None:
    """
    Called from Game.step() after AllPlayersPassed fires with an empty stack.

    START  → advance to ACTION (Loot1 has resolved)
    ACTION → nothing; player must issue EndTurn explicitly
    END    → should not normally occur; no-op
    """
    if game.end_cleanup_pending:
        game.end_cleanup_pending = False
        on_end_turn(game)
    elif game.state.phase == Phase.START:
        game.log.append(PhaseChanged(old_phase=Phase.START, new_phase=Phase.ACTION))
        game.state.phase = Phase.ACTION


def declare_end_turn(game: Game) -> None:
    state = game.state
    matched = game.emit(TurnEnding(state.active_player_id, state.turn_number))
    if matched:
        if state.phase is not Phase.END:
            game.log.append(PhaseChanged(old_phase=state.phase, new_phase=Phase.END))
            state.phase = Phase.END
        game.end_cleanup_pending = True
        game.activate_next_trigger()
        game.priority.reset_to(state.active_player_id)
    else:
        on_end_turn(game)


def force_end_turn(game: Game) -> None:
    state = game.state
    if game.combat is not None:
        game.combat.is_active = False
        game.combat = None
    if state.phase is not Phase.END:
        game.log.append(PhaseChanged(old_phase=state.phase, new_phase=Phase.END))
        state.phase = Phase.END
    game.end_cleanup_pending = True
    game.emit(TurnEnding(state.active_player_id, state.turn_number))


def on_end_turn(game: Game) -> None:
    """
    Execute end-of-turn sequence:
      1. Heal active player to full HP.
      2. Trim active player's hand to ≤ 10 cards.
      3. Emit TurnEnded.
      4. Advance active_player_id to next in turn order.
      5. Reset turn_number, turn_flags, and phase via reset_for_new_turn().
      6. Emit ActivePlayerChanged + PhaseChanged(ACTION→START).
      7. Reset priority to new active player.
      8. Enter START phase (queues Loot1 for new active player).
    """
    state = game.state
    old_active_id = state.active_player_id
    old_turn_number = state.turn_number
    active = state.get_player(old_active_id)

    # All players (including dead) heal to full and clear damage shields at end of every turn
    for player in state.players.values():
        player.hp = player.max_hp
        player.prevent_damage = 0

    # Expire declarative modifiers before legacy per-turn fields are reset.
    game.durations.expire_end_of_turn(old_turn_number)

    # All monsters in slots also heal to full and clear per-turn state at end of every turn
    if game.zones is not None:
        for idx in game.zones.monster_slots.filled_indices():
            monster = game.zones.monster_slots.get(idx)
            if monster is not None:
                monster.current_hp = monster.base_hp
                monster.prevent_damage = 0
                monster.evade_bonus = 0
                monster.attack_bonus = 0

    # Preserve physical cards when applying the existing deterministic hand limit.
    if len(active.hand) > 10:
        assert game.zones is not None
        excess = active.hand[10:]
        game.zones.loot_discard.extend(excess)
        del active.hand[10:]
        for ref in excess:
            game.log.append(
                CardDiscarded(
                    player_id=old_active_id,
                    card_id=ref.card_id,
                    card_name=str(ref.card_id or "unknown"),
                    zone="loot_discard",
                )
            )

    # Recharge: untap end_of_turn items for the player whose turn just ended
    for item in active.items:
        if item.is_tapped and item.recharge_on == "end_of_turn":
            item.untap()

    game.log.append(TurnEnded(player_id=old_active_id, turn_number=old_turn_number))

    # Advance turn
    next_id = state.take_next_turn()
    old_phase = state.phase  # capture before reset_for_new_turn overwrites it
    state.reset_for_new_turn(
        next_id
    )  # sets phase=START, increments turn_number, resets flags

    game.log.append(
        ActivePlayerChanged(old_player_id=old_active_id, new_player_id=next_id)
    )
    game.log.append(PhaseChanged(old_phase=old_phase, new_phase=Phase.START))

    # Re-sync priority to new active player (reset_for_new_turn does not touch priority)
    game.priority.reset_to(next_id)

    # Clear any lingering combat context
    game.combat = None

    # Enter START phase: push Loot1 for the new active player
    enter_start_phase(game)
