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
    run(game)                                          # two people
    run(game, bots={"Bob": scoring_policy(RNG(1))})    # a person and a bot
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping, Sequence
from typing import List, Optional

from agents.registry import POLICIES, Policy
from foursouls.batch import derive_seed
from foursouls.cli.controller import (
    clear_private_view,
    display_board,
    display_events,
    handoff,
    prompt_action,
    prompt_bot,
    prompt_num_players,
    prompt_player_name,
    prompt_seed,
)
from foursouls.engine.events import AllPlayersPassed, Event, GameWon, PriorityPassed
from foursouls.engine.game_loop import Game
from foursouls.engine.observation import Observation
from foursouls.engine.rng import RNG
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


def run(
    game: Game | None = None,
    *,
    bots: Mapping[str, Policy] | None = None,
    debug: bool = False,
) -> None:
    """
    Run the interactive CLI game loop.

    If *game* is None the user is prompted for setup and a game of the
    ``mixed-edition-demo-3c`` profile is built. Otherwise ``bots`` gives the
    policy of each seat of *game* that no person plays. ``debug`` adds internal
    identifiers to the same seat-bound presentation.
    """
    if game is None:
        game, bots = _set_up()
    policies = {PlayerId(seat): policy for seat, policy in (bots or {}).items()}
    if not policies.keys() < set(game.state.turn_order):
        raise ValueError("bots must name seats of the game and leave one to a person")
    _play(game, policies, debug)


def _set_up() -> tuple[Game, dict[str, Policy]]:
    """Ask for the seats and the seed, then build the game and its bots."""
    _WIDTH = 72
    print("=" * _WIDTH)
    print("  Four Souls - CLI")
    print("=" * _WIDTH)
    print()

    n = prompt_num_players()
    player_ids: list[str] = []
    chosen: dict[int, str] = {}
    for i in range(n):
        player_ids.append(prompt_player_name(i, f"P{i + 1}"))
        if len(chosen) < n - 1:
            bot = prompt_bot(player_ids[i], tuple(POLICIES))
            if bot is not None:
                chosen[i] = bot
        elif n > 1:
            print(f"  {player_ids[i]} is human: a game needs at least one person.")

    seed = prompt_seed()
    print()

    game = build_game(MIXED_EDITION_DEMO_3C, player_ids, seed=seed)
    # Each bot draws from its own RNG, never from the one of the game.
    return game, {
        player_ids[i]: POLICIES[bot](RNG(seed=derive_seed(seed, 0, f"policy-{i}")))
        for i, bot in chosen.items()
    }


def _play(game: Game, bots: Mapping[PlayerId, Policy], debug: bool = False) -> None:
    people = [seat for seat in game.state.turn_order if seat not in bots]
    # What each person has yet to read. The game log keeps only the last command.
    unread = {seat: list(game.log.events) for seat in people}
    seated = None
    while not game.game_over:
        forced = game.pass_if_forced()
        if forced is not None:
            _record(unread, forced.events)
            continue

        actor = game.acting_seat
        if actor in bots:
            command = bots[actor](game.observe(actor))
            _record(unread, game.step(command, actor=actor).events)
            continue

        if actor != seated and len(people) > 1 and not handoff(actor):
            break
        seated = actor
        view = game.observe(actor, events=unread[actor])
        _display(view, mixed=bool(bots), debug=debug)
        chosen = prompt_action(view, debug=debug)
        if chosen is None:
            break
        # With only people, everyone reads just what follows the last choice.
        for seat in (actor,) if bots else people:
            unread[seat].clear()
        _record(unread, game.step(chosen.command, actor=actor).events)

    _finish(game, seated, unread, mixed=bool(bots), debug=debug)


def _record(unread: Mapping[PlayerId, list[Event]], events: Sequence[Event]) -> None:
    for pending in unread.values():
        pending.extend(events)


def _without_passes(events: Iterable[Event]) -> tuple[Event, ...]:
    return tuple(
        event
        for event in events
        if not isinstance(event, (PriorityPassed, AllPlayersPassed))
    )


def _display(view: Observation, *, mixed: bool, debug: bool) -> None:
    """Show the board and what happened before it.

    Bots can play hundreds of commands between two prompts, so at a mixed table
    the board comes last, next to the menu, and passes are left out.
    """
    events = tuple(event for event in view.events if event not in view.item_ballots)
    if not mixed:
        display_board(view, debug=debug)
        display_events(events, debug=debug, pending=view.rolls)
        return
    display_events(_without_passes(events), debug=debug, pending=view.rolls)
    display_board(view, debug=debug)


def _finish(
    game: Game,
    seated: PlayerId | None,
    unread: Mapping[PlayerId, list[Event]],
    *,
    mixed: bool,
    debug: bool = False,
) -> None:
    clear_private_view()
    if not game.game_over:
        print("Quit. Goodbye.")
        return
    viewer = seated or next(iter(unread))
    view = game.observe(viewer, events=unread[viewer])
    if mixed:
        display_events(_without_passes(view.events), debug=debug)
    elif seated is not None:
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
