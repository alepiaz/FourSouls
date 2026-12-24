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
from foursouls.model.rolls import RollView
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
        if bots:
            raise ValueError("bots need a game: without one, setup asks for them")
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
    story = _Story(game, bots)
    seated = None
    while not game.game_over:
        events = _advance(game, bots)
        if events is not None:
            story.add(events)
            continue

        actor = game.acting_seat
        if actor != seated and len(story.unread) > 1 and not handoff(actor):
            break
        seated = actor
        view = game.observe(actor, events=story.unread[actor])
        _display(view, story, debug=debug)
        chosen = prompt_action(view, debug=debug)
        if chosen is None:
            break
        story.mark_read(view)
        story.add(game.step(chosen.command, actor=actor).events)

    if story.mixed:  # the bots may end the game before any prompt
        seated = seated or story.first
    reader = seated or story.first
    _finish(game, seated, story.unread[reader], debug, pending=story.rolls[reader])


def _advance(game: Game, bots: Mapping[PlayerId, Policy]) -> Sequence[Event] | None:
    """Play a forced pass or the choice of a bot, or return None for a person."""
    forced = game.pass_if_forced()
    if forced is not None:
        return forced.events
    actor = game.acting_seat
    if actor not in bots:
        return None
    return game.step(bots[actor](game.observe(actor)), actor=actor).events


class _Story:
    """The events that each person has yet to read.

    The game log keeps only the last command. Bots can play hundreds of commands
    between two prompts, so at a mixed table each person reads everything since
    their own last choice, without the passes. With only people, everyone reads
    just what follows the last choice.
    """

    def __init__(self, game: Game, bots: Mapping[PlayerId, Policy]) -> None:
        self.mixed = bool(bots)
        people = [seat for seat in game.state.turn_order if seat not in bots]
        self.first = people[0]
        self.unread: dict[PlayerId, list[Event]] = {seat: [] for seat in people}
        # Dice that were waiting at the last choice of each person at a mixed
        # table. They name a roll that changes and ends before the next prompt.
        self.rolls: dict[PlayerId, tuple[RollView, ...]] = dict.fromkeys(people, ())
        self.add(game.log.events)

    def add(self, events: Iterable[Event]) -> None:
        if self.mixed:
            passes = (PriorityPassed, AllPlayersPassed)
            events = [event for event in events if not isinstance(event, passes)]
        for pending in self.unread.values():
            pending.extend(events)

    def mark_read(self, view: Observation) -> None:
        """Start again after a choice, before its own events are added."""
        for reader in (view.viewer,) if self.mixed else self.unread:
            self.unread[reader].clear()
        if self.mixed:
            self.rolls[view.viewer] = view.rolls


def _display(view: Observation, story: _Story, *, debug: bool) -> None:
    """Show the board and what happened before it.

    With bots that story can be long, so the board comes last, next to the menu.
    """
    events = tuple(event for event in view.events if event not in view.item_ballots)
    pending = (*story.rolls[view.viewer], *view.rolls)
    if story.mixed:
        display_events(events, debug=debug, pending=pending)
    display_board(view, debug=debug)
    if not story.mixed:
        display_events(events, debug=debug, pending=pending)


def _finish(
    game: Game,
    seated: PlayerId | None,
    events: list[Event],
    debug: bool = False,
    *,
    pending: Sequence[RollView] = (),
) -> None:
    clear_private_view()
    if not game.game_over:
        print("Quit. Goodbye.")
        return
    view = game.observe(seated or game.acting_seat, events=events)
    if seated is not None:
        display_events(view.events, debug=debug, pending=pending)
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
