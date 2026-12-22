"""
FourSouls CLI — game factory and interactive main loop.

Usage
-----
    python -m foursouls.cli            # interactive setup
    python -m foursouls.cli --debug    # also show internal IDs and slot indices
    python -m foursouls.cli.app        # same

Programmatic usage::

    from foursouls.cli.app import run
    from foursouls.profiles import MIXED_EDITION_DEMO_3C, build_game
    game = build_game(MIXED_EDITION_DEMO_3C, ["Alice", "Bob"], seed=42)
    run(game)
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from typing import List, Optional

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
from foursouls.model.refs import PlayerId
from foursouls.profiles import MIXED_EDITION_DEMO, MIXED_EDITION_DEMO_3C, build_game

# ─── Game factory ─────────────────────────────────────────────────────────────


def build_demo_game(
    player_ids: Optional[List[str]] = None,
    *,
    seed: int = 0,
    check_conservation: bool = False,
) -> Game:
    """
    Build a ``mixed-edition-demo`` game, at 0 cents, ready for the first step.

    New interactive games start from ``mixed-edition-demo-3c`` instead.

    Parameters
    ----------
    player_ids:
        Display names for each player.  Defaults to ``["P1", "P2"]``.
    seed:
        RNG seed for reproducibility.
    check_conservation:
        Enable physical-card assertions at setup and every completed command.
    """
    return build_game(
        MIXED_EDITION_DEMO,
        player_ids,
        seed=seed,
        check_conservation=check_conservation,
    )


# ─── Main game loop ───────────────────────────────────────────────────────────


def run(game: Game | None = None, *, debug: bool = False) -> None:
    """
    Run the interactive CLI game loop.

    If *game* is None the user is prompted for setup and a game of the
    ``mixed-edition-demo-3c`` profile is built. ``debug`` adds internal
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

        game = build_game(MIXED_EDITION_DEMO_3C, player_ids, seed=seed)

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
