from __future__ import annotations

from typing import TYPE_CHECKING

from foursouls.engine.controlled_effects import hand_limit, player_max_hp
from foursouls.engine.events import (
    ActivePlayerChanged,
    CardDiscarded,
    CardsWouldBeDrawn,
    CharacterActivated,
    PhaseChanged,
    TurnEnded,
    TurnEnding,
    TurnStarted,
)
from foursouls.engine.monster_stats import monster_max_hp
from foursouls.engine.replacement import resolve_inline_amount
from foursouls.model.decisions import DecisionKind
from foursouls.model.phase import NextStep, Phase
from foursouls.model.stack_metadata import (
    ActivationMode,
    StackKind,
    StackMetadata,
    StackSourceKind,
)
from foursouls.model.target import CharacterTarget, HandCardTarget
from foursouls.rulesets.common.effects import DrawLoot1Effect, GrantExtraLootPlayEffect
from foursouls.rulesets.common.items import fire_on_start_of_turn, queue_end_recharges
from foursouls.rulesets.common.shop import open_purchase_choice

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game


def enter_start_phase(game: Game) -> None:
    """Recharge before opening the start-trigger response window."""
    game.state.phase = Phase.START
    active_id = game.state.active_player_id
    game.priority.reset_to(active_id)
    game.start_loot_pending = True
    game.state.turn_flags.loot_plays_allowed = 0

    player = game.state.get_player(active_id)
    if player.character is not None:
        player.character.untap()
    for item in player.items:
        item.untap()

    game.emit(
        TurnStarted(
            turn_number=game.state.turn_number,
            player_id=active_id,
        )
    )

    # Fire on_start_of_turn hooks
    fire_on_start_of_turn(game)

    game.activate_next_trigger()


def draw_start_loot(game: Game) -> None:
    if game.zones is not None:
        effect = DrawLoot1Effect(
            player_id=game.state.active_player_id,
            loot_deck=game.zones.draw_source("loot", game.rng),
            log=game.log,
            game=game,
        )
        proposal = CardsWouldBeDrawn(effect.player_id, 1, "loot_deck")
        resolve_inline_amount(
            game,
            proposal,
            effect.player_id,
            lambda amount: effect.commit_resource(game.state, amount),
        )


def on_activate_character_ability(game: Game) -> None:
    """
    Pay the tap cost, log the activation, push GrantExtraLootPlay onto the
    stack, and give priority to the acting player.

    The acting player is whoever currently holds priority (may differ from
    the active player when used as a response).  The extra loot play is
    granted to the acting player — their character, their benefit.
    """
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


def next_step(game: Game) -> NextStep:
    """Say what happens if every player passes in a row now.

    ``on_all_passed_empty_stack`` acts on this answer, so the two cannot differ.
    """
    if not game.stack.empty():
        return NextStep.STACK
    if game.end_cleanup_pending:
        active = game.state.get_player(game.state.active_player_id)
        over = len(active.hand) > hand_limit(active)
        return NextStep.HAND_LIMIT if over else NextStep.NEXT_TURN
    if game.end_declared:
        return NextStep.END_PHASE
    if game.state.phase is Phase.START:
        return NextStep.TURN_LOOT if game.start_loot_pending else NextStep.ACTION_PHASE
    return _next_declared_step(game)


def _next_declared_step(game: Game) -> NextStep:
    """Say what a declared purchase or attack leads to."""
    from foursouls.engine.dice import attack_roll_is_live
    from foursouls.rulesets.common.legality import attack_targets, purchase_choices

    if game.purchase_declared:
        return NextStep.PURCHASE if purchase_choices(game) else NextStep.NO_PURCHASE
    if game.attack_declared:
        targets, _ = attack_targets(game)
        return NextStep.ATTACK_TARGET if targets else NextStep.NO_ATTACK_TARGET
    if game.combat is None:
        return NextStep.NOTHING
    live = attack_roll_is_live(game, game.combat)
    return NextStep.ATTACK_ROLL if live else NextStep.ATTACK_ENDS


def on_all_passed_empty_stack(game: Game) -> None:
    """Advance the rules window after every player has passed."""
    match next_step(game):
        case NextStep.HAND_LIMIT | NextStep.NEXT_TURN:
            finish_end_phase(game)
        case NextStep.END_PHASE:
            game.end_declared = False
            force_end_turn(game)
        case NextStep.TURN_LOOT:
            game.start_loot_pending = False
            draw_start_loot(game)
        case NextStep.ACTION_PHASE:
            game.state.turn_flags.loot_plays_allowed += 1
            game.log.append(PhaseChanged(old_phase=Phase.START, new_phase=Phase.ACTION))
            game.state.phase = Phase.ACTION
        case NextStep.PURCHASE | NextStep.NO_PURCHASE:
            open_purchase_choice(game)
        case _:
            from foursouls.rulesets.common.combat import advance_combat

            advance_combat(game)


def declare_end_turn(game: Game) -> None:
    game.end_declared = True
    game.priority.reset_to(game.state.active_player_id)


def finish_active_death_cleanup(game: Game) -> None:
    if (
        not game.active_death_cleanup_pending
        or game.game_over
        or not game.stack.empty()
        or game.pending_decision is not None
        or game.resolving_items()
        or game.death_frames
    ):
        return
    game.active_death_cleanup_pending = False
    force_end_turn(game)
    game.activate_next_trigger()


def force_end_turn(game: Game) -> None:
    state = game.state
    if game.end_cleanup_pending:
        return
    if game.combat is not None:
        from foursouls.rulesets.common.combat import end_combat

        end_combat(game, game.combat)
    game.end_declared = False
    game.start_loot_pending = False
    game.attack_declared = False
    game.attack_target_pending = False
    game.purchase_declared = False
    game.log.append(PhaseChanged(old_phase=state.phase, new_phase=Phase.END))
    state.phase = Phase.END
    game.end_cleanup_pending = True
    game.priority.reset_to(state.active_player_id)
    game.emit(TurnEnding(state.active_player_id, state.turn_number))
    queue_end_recharges(game)


def finish_end_phase(game: Game) -> None:
    """Ask the active player for each loot card over the hand limit, then end the turn."""
    active_id = game.state.active_player_id
    active = game.state.get_player(active_id)
    if len(active.hand) > hand_limit(active):
        game.hand_limit_choice = game.ability_engine.rule_decision(
            DecisionKind.HAND_LIMIT,
            active_id,
            f"hand_limit:{game.state.turn_number}:{active_id}",
            tuple(HandCardTarget(active_id, ref) for ref in active.hand),
            game,
        )
        return
    game.end_cleanup_pending = False
    on_end_turn(game)


def discard_excess_loot(game: Game, chosen: HandCardTarget) -> None:
    game.hand_limit_choice = None
    if game.zones is None:
        raise RuntimeError("a hand-limit discard requires game zones")
    game.state.get_player(chosen.player_id).hand.remove(chosen.card_ref)
    game.zones.loot_discard.add(chosen.card_ref)
    card_id = chosen.card_ref.card_id
    game.log.append(
        CardDiscarded(
            player_id=chosen.player_id,
            card_id=card_id,
            card_name=str(card_id or "unknown"),
            zone="loot_discard",
        )
    )
    finish_end_phase(game)


def on_end_turn(game: Game) -> None:
    """
    Execute end-of-turn sequence, after the hand-limit discards:
      1. Heal all players and monsters and expire temporary effects.
      2. Emit TurnEnded.
      3. Advance active_player_id to next in turn order.
      4. Reset turn_number, turn_flags, and phase via reset_for_new_turn().
      5. Emit ActivePlayerChanged + PhaseChanged(END→START).
      6. Reset priority to new active player.
      7. Enter START phase.
    """
    state = game.state
    old_active_id = state.active_player_id
    old_turn_number = state.turn_number

    # All players (including dead) heal to full and clear damage shields at end of every turn
    for player in state.players.values():
        player.hp = player_max_hp(player)
        player.prevent_damage = 0
        player.prevent_damage_instances = 0
        player.capped_shields.clear()
        player.death_resolved = False

    # Expire declarative modifiers before legacy per-turn fields are reset.
    game.durations.expire_end_of_turn(old_turn_number)

    # All monsters in slots also heal to full and clear per-turn state at end of every turn
    if game.zones is not None:
        for idx in game.zones.monster_slots.filled_indices():
            monster = game.zones.monster_slots.get(idx)
            if monster is not None:
                monster.current_hp = monster_max_hp(monster)
                monster.prevent_damage = 0
                monster.prevent_damage_instances = 0
                monster.capped_shields.clear()
                monster.evade_bonus = 0
                monster.attack_bonus = 0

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

    # Enter the new turn after cleanup.
    enter_start_phase(game)
