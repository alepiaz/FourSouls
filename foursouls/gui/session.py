"""Hold a game for its clients, which get scenes and send back offered actions."""

from __future__ import annotations

import re
import secrets
from threading import Lock

from foursouls.cards.names import pretty_name
from foursouls.engine.events import TurnStarted
from foursouls.engine.observation import ActionView
from foursouls.gui.choices import answer
from foursouls.gui.scene import Scene, draw
from foursouls.gui.story import Answer, Happening
from foursouls.hosting import Story, advance, deal_characters, deck_name, new_table
from foursouls.model.commands import ChooseTarget, DeclineDecision
from foursouls.model.refs import CardId, PlayerId
from foursouls.model.target import RollTarget
from foursouls.profiles import CHOSEN_CHARACTERS, PLAYABLE, get_profile
from foursouls.saves import Setup, Table
from foursouls.text import text

LONGEST_NAME = 20
KEPT_TURNS = 4  # that a person can still read, with the one in progress
SEED = re.compile(r"-?[0-9]{1,15}")
RANDOM_SEEDS = 1_000_000  # few digits, so that a person can type one again


class StartError(Exception):
    """A name, a seed, a deck or a character that no game can use."""


class Session:
    """A game between people and bots. No client ever receives the game itself.

    Every accepted action starts a new revision. An action must name the revision
    of the scene it was chosen on, so a choice made on an older one is refused.
    """

    def __init__(self, table: Table, *, revision: int = 1) -> None:
        self._table = table
        self._story = Story(table.game, table.policies, own_screens=True)
        self._lock = Lock()  # a client may send two requests at once
        self._revision = revision
        self.people: tuple[PlayerId, ...] = tuple(self._story.unread)
        # What each person has read: only events that their seat could see. It
        # lives here, because the engine and the saves have no use for it.
        self._read: dict[PlayerId, list[Happening]] = {p: [] for p in self.people}
        self._run_to_a_person()

    def scene(self, seat: PlayerId) -> Scene:
        with self._lock:
            return self._draw(seat)

    def submit(self, seat: PlayerId, revision: object, number: object) -> bool:
        """Play an action offered to a seat, or change nothing and return False."""
        with self._lock:
            if seat not in self._story.unread or type(number) is not int:
                return False
            if type(revision) is not int or revision != self._revision:
                return False
            game = self._table.game
            view = game.observe(seat)
            if game.game_over or not 0 <= number < len(view.actions):
                return False
            self._keep(seat, view.actions[number])
            events = self._table.play(seat, view.actions[number].command)
            self._story.mark_read(seat, view.rolls)
            self._story.add(events)
            self._revision += 1
            self._run_to_a_person()
            return True

    def _run_to_a_person(self) -> None:
        while not self._table.game.game_over:
            events = advance(self._table)
            if events is None:
                return
            self._story.add(events)

    def _keep(self, seat: PlayerId, action: ActionView) -> None:
        """Move what a person has read to the last turns, with their answer."""
        view = self._table.game.observe(seat, events=self._story.unread[seat])
        read = self._read[seat]
        read.extend(view.events)
        command = action.command
        if isinstance(command, DeclineDecision) or (
            isinstance(command, ChooseTarget)
            and not isinstance(command.target, RollTarget)  # the die says it
        ):
            read.append(Answer(seat, answer(view, action)))
        turns = [n for n, event in enumerate(read) if isinstance(event, TurnStarted)]
        if len(turns) > KEPT_TURNS:
            del read[: turns[-KEPT_TURNS]]

    def _draw(self, seat: PlayerId) -> Scene:
        view = self._table.game.observe(seat, events=self._story.unread[seat])
        return draw(view, self._revision, earlier=self._read[seat])

    def ending(self) -> str:
        """Say how to play a finished game again. A game in progress has no ending.

        The seed gives the hidden cards away, so nobody reads it before the end.
        """
        setup, state = self._table.setup, self._table.game.state
        if setup is None or not self._table.game.game_over:
            return ""
        return text("scene.ending", turn=state.turn_number, seed=setup.seed)


class Lobby:
    """What the links open: a game that is given, or games that a person starts.

    A link belongs to a chair, because the name of the person comes with the game.
    """

    def __init__(self, session: Session | None = None, *, seed: int | None = None):
        self._session = session
        self._seed = seed  # proposed for the first game
        self._starts = session is None
        self._lock = Lock()  # two pages of one person may start at once
        self.chairs = session.people if session else (text("program.you"),)

    def screen(self, chair: str) -> dict:
        """Return the scene of a chair, or the start of its game."""
        session = self._session
        if session is None:
            seed = "" if self._seed is None else str(self._seed)
            return {"revision": 0, "start": {"seed": seed, "decks": _decks()}}
        scene = session.scene(self._seat(session, chair))
        # A page that was opened during the game has never seen the start.
        decks = _decks() if self._starts else []
        ending = {"note": session.ending(), "decks": decks}
        return {**scene.as_dict(), "ending": ending if scene.outcome else None}

    def submit(self, chair: str, revision: object, number: object) -> bool:
        session = self._session
        return session is not None and session.submit(
            self._seat(session, chair), revision, number
        )

    def start(
        self, name: object, seed: object, deck: object = "", character: object = ""
    ) -> bool:
        """Start a game against the bot, or return False while one is in progress.

        Every value may be empty. A value that no game can use raises StartError.
        """
        setup = _solo_setup(name, seed, deck, character)
        with self._lock:
            old = self._session
            if not self._starts or (old is not None and not old.ending()):
                return False
            # The count goes on, so an old page cannot act in the new game.
            revision = old.scene(old.people[0]).revision + 1 if old else 1
            self._session = Session(new_table(setup), revision=revision)
            return True

    def _seat(self, session: Session, chair: str) -> PlayerId:
        return session.people[self.chairs.index(chair)]


def _choices(profile_id: str) -> tuple[CardId, ...]:
    """Return the characters that the person can choose with a profile."""
    chosen = profile_id in CHOSEN_CHARACTERS
    return get_profile(profile_id).characters if chosen else ()


def _decks() -> list[dict]:
    """List what the start of the page offers. The first one is the default."""
    return [
        {
            "id": profile_id,
            "name": deck_name(profile_id),
            "characters": [
                {"id": card_id, "name": pretty_name(card_id)}
                for card_id in _choices(profile_id)
            ],
        }
        for profile_id in PLAYABLE
    ]


def _chosen(deck: object, character: object) -> tuple[str, CardId | None]:
    """Return the profile and the person's character, None if it assigns them."""
    profile = PLAYABLE[0] if deck == "" else deck
    if not isinstance(profile, str) or profile not in PLAYABLE:
        raise StartError("no such deck")
    offered = _choices(profile)
    if character == "":
        return profile, offered[0] if offered else None
    for card_id in offered:
        if card_id == character:
            return profile, card_id
    raise StartError("no such character in this deck")


def _person(name: str) -> str:
    name = name.strip() or "Ann"
    if len(name) > LONGEST_NAME or not name.isprintable():
        raise StartError("the name is too long or has hidden characters")
    return name


def _solo_setup(name: object, seed: object, deck: object, character: object) -> Setup:
    if not isinstance(name, str) or not isinstance(seed, str):
        raise StartError("a name and a seed are texts")
    profile, mine = _chosen(deck, character)
    name, seed = _person(name), seed.strip()
    if seed and not SEED.fullmatch(seed):
        raise StartError("a seed is a whole number")
    bot = "Ann" if name.casefold() == "bob" else "Bob"  # seats have different names
    number = int(seed) if seed else secrets.randbelow(RANDOM_SEEDS)
    seats = (name, bot)
    dealt = deal_characters(profile, seats, {name: mine}, number) if mine else ()
    return Setup(profile, number, seats, {bot: "scoring"}, dealt)
