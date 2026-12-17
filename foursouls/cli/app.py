"""
FourSouls CLI — game factory and interactive main loop.

Usage
-----
    python -m foursouls.cli            # interactive setup
    python -m foursouls.cli --debug    # also show internal IDs and slot indices
    python -m foursouls.cli.app        # same

Programmatic usage::

    from foursouls.cli.app import build_demo_game, run
    game = build_demo_game(["Alice", "Bob"], seed=42)
    run(game)
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from typing import List, Optional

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
from foursouls.cli.controller import (
    clear_private_view,
    display_board,
    display_events,
    handoff,
    prompt_action,
    prompt_num_players,
    prompt_player_name,
    prompt_seed,
)
from foursouls.engine.events import Event, GameWon
from foursouls.engine.game_loop import Game
from foursouls.engine.rng import RNG
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game

# ─── Deck builders ────────────────────────────────────────────────────────────


def _make_deck(prefix: str, pool: list[tuple]) -> List[CardRef]:
    """Build distinct runtime cards from an explicit demo distribution."""
    return [
        CardRef(InstanceId(f"{prefix}-{index}"), card_id)
        for index, card_id in enumerate(
            card_id for card_id, count in pool for _ in range(count)
        )
    ]


def _loot_deck() -> List[CardRef]:
    """40-card demo deck covering all implemented loot definitions."""
    return _make_deck(
        "loot",
        [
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
        ],
    )


def _treasure_deck() -> List[CardRef]:
    """Demo treasures with functional effects; starting eternals stay separate."""
    return _make_deck("treasure", [(DRY_BABY, 4), (MEAT_BANG, 4), (MAMA_MEGA, 4)])


def _monster_deck() -> List[CardRef]:
    """35-card demo pool (nine soul-bearing copies); not an official distribution."""
    return _make_deck(
        "monster",
        [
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
        ],
    )


# ─── Game factory ─────────────────────────────────────────────────────────────


def build_demo_game(
    player_ids: Optional[List[str]] = None,
    *,
    seed: int = 0,
    check_conservation: bool = False,
) -> Game:
    """
    Build a fully initialized game ready for the first step.

    Parameters
    ----------
    player_ids:
        Display names for each player.  Defaults to ``["P1", "P2"]``.
    seed:
        RNG seed for reproducibility.
    check_conservation:
        Enable physical-card assertions at setup and every completed command.
    """
    if player_ids is None:
        player_ids = ["P1", "P2"]

    _CHAR_POOL = [ISAAC, MAGDALENE, CAIN, EVE]

    players = []
    for i, pid in enumerate(player_ids):
        char_card_id = _CHAR_POOL[i % len(_CHAR_POOL)]
        char_def = get_character_def(char_card_id)
        p = PlayerState(
            player_id=PlayerId(pid),
            max_hp=char_def.base_hp,
            hp=char_def.base_hp,
            attack=char_def.attack,
        )
        p.character = ItemInPlay(
            card_ref=CardRef(InstanceId(f"char-{i}"), char_card_id), eternal=True
        )
        players.append(p)
    state = GameState.from_players(players)

    return setup_game(
        state,
        loot_cards=_loot_deck(),
        treasure_cards=_treasure_deck(),
        monster_cards=_monster_deck(),
        rng=RNG(seed=seed),
        starting_hand_size=3,
        shop_size=2,
        monster_slot_count=2,
        check_conservation=check_conservation,
    )


# ─── Main game loop ───────────────────────────────────────────────────────────


def run(game: Game | None = None, *, debug: bool = False) -> None:
    """
    Run the interactive CLI game loop.

    If *game* is None the user is prompted for setup and a demo game
    is constructed via :func:`build_demo_game`. ``debug`` adds internal
    identifiers to the same seat-bound presentation.
    """
    if game is None:
        _WIDTH = 72
        print("=" * _WIDTH)
        print("  Four Souls - CLI")
        print("=" * _WIDTH)
        print()

        n = prompt_num_players()
        player_ids: List[str] = []
        for i in range(n):
            player_ids.append(prompt_player_name(i, f"P{i + 1}"))

        seed = prompt_seed()
        print()

        game = build_demo_game(player_ids, seed=seed)

    _play(game, debug)


def _play(game: Game, debug: bool = False) -> None:
    seated = None
    events = list(game.log.events)
    while not game.game_over:
        forced = game.pass_if_forced()
        if forced is not None:
            events.extend(forced.events)
            continue

        actor = game.acting_seat
        if actor != seated and len(game.state.turn_order) > 1 and not handoff(actor):
            break
        seated = actor
        view = game.observe(actor, events=events)
        display_board(view, debug=debug)
        display_events(
            tuple(event for event in view.events if event not in view.item_ballots),
            debug=debug,
            pending=view.rolls,
        )
        chosen = prompt_action(view, debug=debug)
        if chosen is None:
            break
        events = list(game.step(chosen.command, actor=actor).events)

    _finish(game, seated, events, debug)


def _finish(
    game: Game, seated: PlayerId | None, events: list[Event], debug: bool = False
) -> None:
    clear_private_view()
    if not game.game_over:
        print("Quit. Goodbye.")
        return
    view = game.observe(seated or game.acting_seat, events=events)
    if seated is not None:
        display_events(view.events, debug=debug)
    winners = [
        str(event.player_id) for event in view.events if isinstance(event, GameWon)
    ]
    if len(winners) > 1:
        print(f"Game over. Tie between {', '.join(winners)}.")
    elif winners:
        print(f"Game over. {winners[0]} wins!")
    else:
        print("Game over.")


# ─── Entry point ──────────────────────────────────────────────────────────────


def main(argv: Sequence[str] | None = None) -> None:
    """Console-script entry point."""
    parser = argparse.ArgumentParser(prog="python -m foursouls.cli")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="show internal IDs and slot indices from the same seat view",
    )
    args = parser.parse_args(argv)
    try:
        run(debug=args.debug)
    except KeyboardInterrupt:
        print("\nInterrupted. Goodbye.")


if __name__ == "__main__":
    main()
