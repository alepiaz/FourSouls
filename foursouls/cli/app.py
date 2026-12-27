"""
FourSouls CLI — game factory and interactive main loop.

Usage
-----
    python -m foursouls.cli            # interactive setup
    python -m foursouls.cli --load F   # continue the game saved in file F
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
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import List, Optional

from agents.registry import POLICIES, Policy
from foursouls.cli.controller import (
    clear_private_view,
    display_board,
    display_events,
    handoff,
    prompt_action,
    prompt_bot,
    prompt_character,
    prompt_deck,
    prompt_num_players,
    prompt_player_name,
    prompt_seed,
)
from foursouls.engine.events import (
    Event,
    GameWon,
    TurnEnded,
)
from foursouls.engine.game_loop import Game
from foursouls.engine.observation import Observation
from foursouls.hosting import Story, advance, deal_characters, new_table
from foursouls.model.refs import CardId, PlayerId
from foursouls.model.rolls import RollView
from foursouls.profiles import (
    CHOSEN_CHARACTERS,
    MIXED_EDITION_DEMO,
    PLAYABLE,
    build_game,
    get_profile,
)
from foursouls.saves import (
    FOLDER,
    SaveError,
    Setup,
    Table,
    new_path,
    read_save,
    replay,
    write_save,
)

# ─── Game factory ─────────────────────────────────────────────────────────────


def build_demo_game(
    player_ids: Optional[List[str]] = None,
    *,
    seed: int = 0,
    check_conservation: bool = False,
) -> Game:
    """
    Build a ``mixed-edition-demo`` game, at 0 cents, ready for the first step.

    New interactive games ask for a profile, by default ``mixed-edition-demo-3c``.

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

    If *game* is None the user is prompted for setup, which includes the profile.
    Otherwise ``bots`` gives the policy of each seat of *game* that no person
    plays. ``debug`` adds internal identifiers to the same seat-bound presentation.
    """
    if game is None:
        if bots:
            raise ValueError("bots need a game: without one, setup asks for them")
        table = new_table(_set_up())
        _play(table, Story(table.game, table.policies), debug)
        return
    policies = {PlayerId(seat): policy for seat, policy in (bots or {}).items()}
    if not policies.keys() < set(game.state.turn_order):
        raise ValueError("bots must name seats of the game and leave one to a person")
    _play(Table(game, policies), Story(game, policies), debug)


def resume(path: Path, *, debug: bool = False) -> None:
    """Continue a saved game, or raise SaveError before showing any of it."""
    save = read_save(path)
    table = new_table(save.setup)
    story = Story(table.game, table.policies)
    for done in replay(save, table):
        if done.chooser is not None and done.chooser in story.unread:
            story.mark_read(done.chooser, done.rolls)
        story.add(done.events)
    table.path = path.resolve()
    _play(table, story, debug)


def _set_up() -> Setup:
    """Ask for the cards, the seats and the seed of a new game."""
    _WIDTH = 72
    print("=" * _WIDTH)
    print("  Four Souls - CLI")
    print("=" * _WIDTH)
    print()
    print("The game is saved at the end of every turn and when you quit, in the folder")
    print(f"{'/'.join(FOLDER)} of your home folder. Do not open or share these files:")
    print("they reveal the hidden cards, in the hands and in the decks.")
    print()

    profile_id = prompt_deck(PLAYABLE)
    # The characters that a person can still take. The seed draws those of the bots.
    free: list[CardId] = []
    if profile_id in CHOSEN_CHARACTERS:
        free.extend(get_profile(profile_id).characters)
    characters: dict[str, CardId] = {}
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
        if free and i not in chosen:
            characters[player_ids[i]] = prompt_character(player_ids[i], free)
            free.remove(characters[player_ids[i]])

    seed = prompt_seed()
    print()

    bots = {player_ids[i]: bot for i, bot in chosen.items()}
    seats = tuple(player_ids)
    dealt = deal_characters(profile_id, seats, characters, seed) if characters else ()
    return Setup(profile_id, seed, seats, bots, dealt)


def _play(table: Table, story: Story, debug: bool = False) -> None:
    try:
        _play_to_the_end(table, story, debug)
    except KeyboardInterrupt:
        # A command may be half done, so the last save stays as it is.
        print()
        _show_save(table)
        raise


def _play_to_the_end(table: Table, story: Story, debug: bool) -> None:
    game = table.game
    seated = None
    while not game.game_over:
        events = advance(table)
        if events is not None:
            _follow(table, story, events)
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
        story.mark_read(view.viewer, view.rolls)
        _follow(table, story, table.play(actor, chosen.command))

    if game.game_over:
        _show_ending(game, story, seated, debug)
    else:
        _quit(table)


def _follow(table: Table, story: Story, events: Sequence[Event]) -> None:
    """Take note of a command that was played, and save the game after a turn."""
    story.add(events)
    if table.setup is not None and any(isinstance(e, TurnEnded) for e in events):
        story.problem = _save(table)


def _show_ending(
    game: Game, story: Story, seated: PlayerId | None, debug: bool
) -> None:
    """Tell the last person who chose how the game ended."""
    if story.mixed:  # the bots may end the game before any prompt
        seated = seated or story.first
    reader = seated or story.first
    _finish(game, seated, story.unread[reader], debug, pending=story.rolls[reader])


def _display(view: Observation, story: Story, *, debug: bool) -> None:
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
    if story.problem is not None:
        print(story.problem)


def _finish(
    game: Game,
    seated: PlayerId | None,
    events: list[Event],
    debug: bool = False,
    *,
    pending: Sequence[RollView] = (),
) -> None:
    clear_private_view()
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


def _quit(table: Table) -> None:
    """Leave a game that is not over, after clearing the last private view."""
    clear_private_view()
    if table.setup is not None:
        problem = _save(table)
        if problem is not None:
            print(problem)
        _show_save(table)
    print("Quit. Goodbye.")


def _save(table: Table) -> str | None:
    """Save the game to its own file, or return why it was not possible.

    A game that cannot be saved goes on, and the next turn tries again.
    """
    try:
        path = table.path or new_path()
        write_save(table, path)
    except (OSError, ValueError, RuntimeError) as error:  # RuntimeError: no home
        return f"The game was not saved: {error}"
    table.path = path
    return None


def _show_save(table: Table) -> None:
    """Say how to continue from the last save, if there is one."""
    if table.path is not None:
        print("Continue from the last save with:")
        print(f'python -m foursouls.cli --load "{table.path}"')


# ─── Entry point ──────────────────────────────────────────────────────────────


def main(argv: Sequence[str] | None = None) -> None:
    """Console-script entry point."""
    parser = argparse.ArgumentParser(prog="python -m foursouls.cli")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="show internal IDs and slot indices from the same seat view",
    )
    parser.add_argument(
        "--load",
        type=Path,
        metavar="FILE",
        help=f"continue the game saved in FILE (saves go to ~/{'/'.join(FOLDER)})",
    )
    args = parser.parse_args(argv)
    try:
        if args.load is None:
            run(debug=args.debug)
        else:
            resume(args.load, debug=args.debug)
    except SaveError as error:
        parser.exit(2, f"{args.load}: {error}\n")
    except KeyboardInterrupt:
        print("\nInterrupted. Goodbye.")


if __name__ == "__main__":
    main()
