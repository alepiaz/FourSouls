from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from foursouls.cards.loot import is_trinket, make_loot_effect
from foursouls.cards.validation import validate_card_ref
from foursouls.engine.controlled_effects import loot_play_modifier
from foursouls.engine.events import LootPlayed
from foursouls.engine.printed_sequence import PrintedSequence
from foursouls.model.abilities import AbilityContext, AbilitySource
from foursouls.model.phase import Phase
from foursouls.model.refs import CardRef, PlayerId
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.model.target import AnyTarget
from foursouls.rulesets.common.effects import PlayLootEffect

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game


def ordinary_loot_play_available(game: Game) -> bool:
    return _ordinary_loot_plays(game) > 0


def _ordinary_loot_plays(game: Game) -> int:
    state = game.state
    flags = state.turn_flags
    allowance = flags.loot_plays_allowed
    if state.phase is not Phase.START and allowance:
        allowance += loot_play_modifier(state.get_player(state.active_player_id))
    return allowance - flags.loot_plays_used


def loot_plays_left(game: Game, player_id: PlayerId) -> int:
    """Count the loot cards that a player can still play now."""
    left = game.state.turn_flags.extra_loot_plays.get(str(player_id), 0)
    if player_id == game.state.active_player_id:
        left += max(0, _ordinary_loot_plays(game))
    return left


def on_play_loot(
    game: Game, card_ref: CardRef, target: Optional[AnyTarget] = None
) -> None:
    """
    Handle a PlayLoot command:
      1. Determine who is playing: priority holder for off-turn plays, active
         player otherwise.
      2. Remove the card from that player's hand (cost).
      3. Update the appropriate quota counter.
      4. Emit LootPlayed.
      5. Build the card's effect, wrapped in PlayLootEffect for discard.
      6. Push onto the stack.
    """
    assert game.zones is not None, "on_play_loot requires game.zones"
    validate_card_ref(card_ref, "loot", location="loot play")

    active_id = game.state.active_player_id
    player_id = game.priority.current()
    player = game.state.get_player(player_id)

    inner = make_loot_effect(
        card_ref.card_id,
        player_id,
        target=target,
        monster_slots=game.zones.monster_slots,
        rng=game.rng,
        loot_deck=game.zones.draw_source("loot", game.rng),
        log=game.log,
        game=game,
        source_card_ref=card_ref,
        stack=game.stack,
    )

    player.hand.remove(card_ref)

    flags = game.state.turn_flags
    if player_id == active_id and ordinary_loot_play_available(game):
        flags.loot_plays_used += 1
    else:
        pid = str(player_id)
        flags.extra_loot_plays[pid] = max(0, flags.extra_loot_plays.get(pid, 0) - 1)

    card_name = str(card_ref.card_id)
    game.log.append(
        LootPlayed(
            player_id=player_id,
            card_id=card_ref.card_id,
            card_name=card_name,
        )
    )

    effect = PlayLootEffect(
        card_ref=card_ref,
        inner=inner,
        loot_discard=game.zones.loot_discard,
        player_id=player_id,
        log=game.log,
        is_trinket=is_trinket(card_ref.card_id),
        game=game,
    )

    game.push_to_stack(
        controller_id=player_id,
        metadata=StackMetadata(StackKind.LOOT_PLAY, StackSourceKind.LOOT, card_ref),
        effect=effect,
        label=f"PlayLoot:{card_ref.card_id}",
        context=AbilityContext(
            f"{card_ref.instance_id}:loot",
            AbilitySource(card_ref, "loot", str(card_ref.instance_id)),
            player_id,
            ability_id="loot",
            payer_id=player_id,
        )
        if isinstance(inner, PrintedSequence)
        else None,
    )
