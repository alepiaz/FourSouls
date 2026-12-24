"""What every client of a game needs: its bots, forced passes and unread events."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from agents.registry import POLICIES, Policy
from foursouls.batch import derive_seed
from foursouls.engine.events import AllPlayersPassed, Event, PriorityPassed
from foursouls.engine.game_loop import Game
from foursouls.engine.rng import RNG
from foursouls.model.commands import PassPriority
from foursouls.model.refs import PlayerId
from foursouls.model.rolls import RollView
from foursouls.profiles import build_game, get_profile
from foursouls.saves import Setup, Table


def new_table(setup: Setup) -> Table:
    """Build a new game and its bots."""
    game = build_game(get_profile(setup.profile_id), setup.seats, seed=setup.seed)
    # Each bot draws from its own RNG, never from the one of the game.
    rngs = {
        seat: RNG(seed=derive_seed(setup.seed, 0, f"policy-{position}"))
        for position, seat in enumerate(setup.seats)
        if seat in setup.bots
    }
    policies = {
        PlayerId(seat): POLICIES[setup.bots[seat]](rng) for seat, rng in rngs.items()
    }
    return Table(game, policies, setup, rngs)


def advance(table: Table) -> Sequence[Event] | None:
    """Play a forced pass or the choice of a bot, or return None for a person."""
    game, actor = table.game, table.game.acting_seat
    forced = game.pass_if_forced()
    if forced is not None:
        table.record(actor, PassPriority())
        return forced.events
    if actor not in table.policies:
        return None
    return table.play(actor, table.policies[actor](game.observe(actor)))


class Story:
    """The events that each person has yet to read.

    The game log keeps only the last command. Bots can play hundreds of commands
    between two prompts, so at a mixed table each person reads everything since
    their own last choice, without the passes. The same holds with only people when
    each has a screen of their own. On one shared screen, everyone reads just what
    follows the last choice.
    """

    def __init__(
        self,
        game: Game,
        bots: Mapping[PlayerId, Policy],
        *,
        own_screens: bool = False,
    ) -> None:
        self.mixed = bool(bots) or own_screens
        people = [seat for seat in game.state.turn_order if seat not in bots]
        self.first = people[0]
        self.problem: str | None = None  # why the last turn was not saved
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

    def mark_read(self, chooser: PlayerId, rolls: tuple[RollView, ...]) -> None:
        """Start again after a choice, before its own events are added."""
        for reader in (chooser,) if self.mixed else self.unread:
            self.unread[reader].clear()
        if self.mixed:
            self.rolls[chooser] = rolls
