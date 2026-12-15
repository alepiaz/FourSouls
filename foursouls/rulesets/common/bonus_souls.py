"""Immediate bonus-soul grants and retirement at committed engine transitions."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY
from foursouls.cards.loot import item_characteristics
from foursouls.engine.bonus_souls import BonusSoulMetrics, plan_bonus_soul_claims

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.model.player_state import PlayerState
    from foursouls.model.refs import CardRef, PlayerId


def bonus_soul_metrics(player: PlayerState) -> BonusSoulMetrics:
    return BonusSoulMetrics(
        cents=player.cents,
        hand_size=len(player.hand),
        guppy_items=sum(
            item_characteristics(item.card_ref.card_id).is_guppy
            for item in player.items
        ),
    )


def claim_bonus_souls(game: Game, player_id: PlayerId) -> tuple[CardRef, ...]:
    """Grant qualifying souls to one seat after an authoritative resource gain.

    No priority or victory adjudication is introduced here. The existing
    resolution boundary owns the victory check, including simultaneous wins.
    """
    return claim_bonus_souls_for_seats(game, (player_id,))


def claim_bonus_souls_for_seats(
    game: Game, seats: Sequence[PlayerId]
) -> tuple[CardRef, ...]:
    """Evaluate only after an entire atomic transfer has committed."""
    zones = game.zones
    if zones is None or not zones.bonus_souls.active or game.game_over or not seats:
        return ()
    from foursouls.cards.names import pretty_name
    from foursouls.engine.events import SoulGranted
    from foursouls.model.target import SoulTarget

    snapshots = [
        (seat, bonus_soul_metrics(game.state.get_player(seat)))
        for seat in dict.fromkeys(seats)
    ]

    # No claims are mutated until the entire batch has been planned.
    granted = []
    for ref, seat in plan_bonus_soul_claims(zones.bonus_souls, snapshots):
        if not zones.bonus_souls.claim(ref):
            raise RuntimeError("Eligible bonus soul lost its active identity")
        game.state.get_player(seat).souls.append(ref)
        game.register_play_card("soul", SoulTarget(seat, ref))
        game.log.append(SoulGranted(seat, ref, pretty_name(ref.card_id)))
        granted.append(ref)
    return tuple(granted)


def retire_removed_bonus_soul(game: Game, ref: CardRef) -> bool:
    """Route a removed physical bonus soul outside all decks; false for others.

    Caller must already have validated the live soul target and removed it from
    the owning player's soul area. Ordinary souls retain their existing route.
    """
    if ref.card_id not in BONUS_SOUL_REGISTRY:
        return False
    zones = game.zones
    if zones is None or not zones.bonus_souls.retire_claimed(ref):
        raise RuntimeError("Removed bonus soul did not belong to the claimed supply")
    game.retire_play_card(ref, "soul")
    return True
