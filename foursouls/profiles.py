"""Named game profiles: everything that defines a new game except its RNG seed.

The CLI, the diagnostics and scenario replay build their games from here, so a
profile ID means the same game in all three. Callers of ``setup_game()`` that
prepare their own state do not go through a profile.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from foursouls.cards.characters import CAIN, EVE, ISAAC, MAGDALENE, get_character_def
from foursouls.cards.loot import (
    BLANK_RUNE,
    BOMB_BANG,
    BUTTER_BEAN,
    DIME,
    FOUR_CENTS,
    GOLD_BOMB_BANG_BANG,
    LOOT_COIN,
    NICKEL,
    SOUL_HEART,
    THREE_CENTS,
    TWO_CENTS,
)
from foursouls.cards.monsters import (
    ATTACK_FLY,
    BIG_SPIDER,
    BONY,
    BOOM_FLY,
    CARRION_QUEEN,
    CLOTTY,
    CURSED_CHEST,
    CURSED_GAPER,
    DINGA,
    DIP,
    FLY,
    GAPER,
    HEADLESS_HORSEMAN,
    HORF,
    MEGA_FATTY,
    MONSTRO,
    MULLIBOIL,
    PALE_FATTY,
    RED_HOST,
    SPIDER,
    WE_NEED_TO_GO_DEEPER,
)
from foursouls.cards.treasures import DRY_BABY, MAMA_MEGA, MEAT_BANG
from foursouls.engine.game_loop import Game
from foursouls.engine.rng import RNG
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.piles import DeckKind
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game

DeckList = tuple[tuple[CardId, int], ...]


@dataclass(frozen=True, slots=True)
class GameProfile:
    """A complete game definition. Deck order and counts fix the physical IDs."""

    profile_id: str
    loot: DeckList
    treasure: DeckList
    monster: DeckList
    seats: tuple[str, ...]  # used when the caller names no players
    characters: tuple[CardId, ...]  # by seat, starting over after the last one
    starting_seat: int  # position in seat order
    starting_hand_size: int
    shop_size: int
    monster_slot_count: int
    starting_cents: int

    def deck(self, kind: DeckKind) -> list[CardRef]:
        """Return the unshuffled deck, one distinct physical card per copy."""
        pool: DeckList = getattr(self, kind)
        card_ids = [card_id for card_id, count in pool for _ in range(count)]
        return [
            CardRef(InstanceId(f"{kind}-{index}"), card_id)
            for index, card_id in enumerate(card_ids)
        ]


# A hand-built mix of editions, not an official distribution. Starting eternals
# come from the characters and are not part of the treasure deck.
MIXED_EDITION_DEMO = GameProfile(
    profile_id="mixed-edition-demo",
    loot=(
        (LOOT_COIN, 11),
        (DIME, 1),
        (TWO_CENTS, 6),
        (THREE_CENTS, 4),
        (FOUR_CENTS, 3),
        (NICKEL, 2),
        (BOMB_BANG, 4),
        (GOLD_BOMB_BANG_BANG, 1),
        (SOUL_HEART, 3),
        (BLANK_RUNE, 2),
        (BUTTER_BEAN, 3),
    ),
    treasure=((DRY_BABY, 4), (MEAT_BANG, 4), (MAMA_MEGA, 4)),
    monster=(
        (FLY, 2),
        (DIP, 1),
        (BONY, 1),
        (GAPER, 1),
        (CURSED_GAPER, 1),
        (RED_HOST, 1),
        (SPIDER, 2),
        (PALE_FATTY, 1),
        (HORF, 2),
        (DINGA, 2),
        (ATTACK_FLY, 2),
        (BOOM_FLY, 2),
        (CLOTTY, 2),
        (MULLIBOIL, 2),
        (BIG_SPIDER, 2),
        (MONSTRO, 2),
        (MEGA_FATTY, 1),
        (CARRION_QUEEN, 3),
        (HEADLESS_HORSEMAN, 3),
        (CURSED_CHEST, 1),
        (WE_NEED_TO_GO_DEEPER, 1),
    ),
    seats=("P1", "P2"),
    characters=(ISAAC, MAGDALENE, CAIN, EVE),
    starting_seat=0,
    starting_hand_size=3,
    shop_size=2,
    monster_slot_count=2,
    starting_cents=0,
)

# The same game with the 3 cents that the official setup deals to each player.
# Characters are still assigned by seat, so this is not an official setup.
MIXED_EDITION_DEMO_3C = replace(
    MIXED_EDITION_DEMO, profile_id="mixed-edition-demo-3c", starting_cents=3
)

PROFILES = {
    profile.profile_id: profile
    for profile in (MIXED_EDITION_DEMO, MIXED_EDITION_DEMO_3C)
}


def get_profile(profile_id: str) -> GameProfile:
    """Return a registered profile, or raise ``ValueError`` for an unknown ID."""
    try:
        return PROFILES[profile_id]
    except (KeyError, TypeError):
        raise ValueError(f"unknown game profile: {profile_id!r}") from None


def _player(profile: GameProfile, seat: int, name: str) -> PlayerState:
    card_id = profile.characters[seat % len(profile.characters)]
    character = get_character_def(card_id)
    return PlayerState(
        player_id=PlayerId(name),
        max_hp=character.base_hp,
        hp=character.base_hp,
        attack=character.attack,
        cents=profile.starting_cents,
        character=ItemInPlay(
            card_ref=CardRef(InstanceId(f"char-{seat}"), card_id), eternal=True
        ),
    )


def build_game(
    profile: GameProfile,
    player_ids: Sequence[str] | None = None,
    *,
    seed: int = 0,
    check_conservation: bool = False,
) -> Game:
    """Build a game ready for its first step.

    ``player_ids`` replaces the profile's seat names and may change how many
    players take part. ``check_conservation`` enables physical-card assertions
    at setup and after every completed command.
    """
    names = profile.seats if player_ids is None else player_ids
    players = [_player(profile, seat, name) for seat, name in enumerate(names)]
    state = GameState.from_players(players)
    return setup_game(
        state,
        loot_cards=profile.deck("loot"),
        treasure_cards=profile.deck("treasure"),
        monster_cards=profile.deck("monster"),
        rng=RNG(seed=seed),
        starting_hand_size=profile.starting_hand_size,
        shop_size=profile.shop_size,
        monster_slot_count=profile.monster_slot_count,
        starter_id=state.turn_order[profile.starting_seat],
        check_conservation=check_conservation,
    )
