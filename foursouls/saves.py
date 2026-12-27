"""Save a game to a file and rebuild it by playing its commands again.

The file holds what defines the game and every command so far, never the state
itself. ``replay`` accepts only commands that the rebuilt game offers, and checks
that the game ends up exactly as it was. Bots are not asked again: their recorded
commands are played, and their RNGs continue from the saved state.

The file gives hidden cards away, so it is not something a player should read.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any, cast

import agents
import foursouls
from agents.registry import Policy
from foursouls.diagnostics import _digest, _json, _summary
from foursouls.engine.events import Event
from foursouls.engine.game_loop import Game
from foursouls.engine.rng import RNG
from foursouls.model.commands import Command, PassPriority
from foursouls.model.refs import PlayerId
from foursouls.model.rolls import RollView
from foursouls.profiles import PROFILES
from foursouls.scenario import _matching_commands

FORMAT = "four-souls-save"
VERSION = 1
FOLDER = (".foursouls", "saves")  # in the home folder of the player

PACKAGES = tuple(Path(str(package.__file__)).parent for package in (agents, foursouls))


class SaveError(ValueError):
    """A saved game that cannot be continued, with a reason for the player."""


@dataclass(frozen=True, slots=True)
class Setup:
    """Everything that defines a new game and who plays it."""

    profile_id: str
    seed: int
    seats: tuple[str, ...]
    bots: Mapping[str, str] = field(default_factory=dict)  # seat to registry name
    # In seat order. Empty when the profile assigns the characters by seat.
    characters: tuple[str, ...] = ()


@dataclass(slots=True)
class Table:
    """A game in progress, its bots and the commands played so far.

    A table without ``setup`` was built from code and cannot be saved, because
    nothing says how to build the same game again.
    """

    game: Game
    policies: Mapping[PlayerId, Policy]
    setup: Setup | None = None
    rngs: Mapping[str, RNG] = field(default_factory=dict)  # of the bots, by seat
    moves: list[dict] = field(default_factory=list)
    path: Path | None = None  # the file of this game, once it has one

    def play(self, actor: PlayerId, command: Command) -> Sequence[Event]:
        events = self.game.step(command, actor=actor).events
        self.record(actor, command)
        return events

    def record(self, actor: PlayerId, command: Command) -> None:
        """Note a command that the game has already played."""
        self.moves.append({"actor": actor, "command": asdict(cast(Any, command))})


@dataclass(frozen=True, slots=True)
class Save:
    """The checked content of a file."""

    setup: Setup
    moves: list[dict]
    rngs: dict[str, list]
    state: str


def code_fingerprint() -> str:
    """Identify the game code on disk, installed or not, without Git.

    It covers every file of both packages. Line ends do not count, because Git may
    change them at checkout.
    """
    digest = sha256()
    for root in PACKAGES:
        files = {path.relative_to(root).as_posix(): path for path in root.rglob("*")}
        for name, path in sorted(files.items()):
            if path.is_file() and "__pycache__" not in path.parts:
                content = path.read_bytes().replace(b"\r\n", b"\n")
                header = f"{root.name}/{name}\0{len(content)}\0"
                digest.update(header.encode() + content)
    return digest.hexdigest()


# Taken when the program starts, because the files can change while a game is open. A
# few modules load only at first use, so the check of the replayed state still counts.
RUNNING_CODE = code_fingerprint()


def new_path() -> Path:
    """Name the file of a new game after the current time, in the player's folder."""
    folder = Path("~", *FOLDER).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{datetime.now():%Y-%m-%d_%H-%M-%S}"
    path, copy = folder / f"{name}.json", 1
    while path.exists():
        copy += 1
        path = folder / f"{name}_{copy}.json"
    return path


def write_save(table: Table, path: Path) -> None:
    """Write the table to a file, which appears only when it is complete."""
    if table.setup is None:
        raise ValueError("a game built from code cannot be saved")
    # A file there would change the fingerprint and make itself unusable.
    if any(path.resolve().is_relative_to(root.resolve()) for root in PACKAGES):
        raise ValueError("choose a folder outside the code of the game")
    content = {
        "format": FORMAT,
        "version": VERSION,
        "code": RUNNING_CODE,
        "setup": asdict(table.setup),
        "moves": table.moves,
        "rngs": {seat: rng.get_state() for seat, rng in table.rngs.items()},
        "state": _digest(_summary(table.game)),
    }
    text = _json({**content, "sha256": _digest(content)}) + "\n"
    # Not tempfile: on Windows it retries for ever in a folder that takes no files.
    partial = path.with_name(f".save-{os.getpid()}.tmp")
    try:
        # Only this user may read it, because it reveals the hidden cards.
        handle = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with open(handle, "w", encoding="utf-8") as output:
            output.write(text)
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)


def read_save(path: Path) -> Save:
    """Read a file that this same game code can continue, or raise SaveError."""
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise SaveError(f"The file cannot be read: {error.strerror}.") from error
    except (ValueError, RecursionError) as error:
        raise SaveError("The file is damaged or is not a saved game.") from error
    if not isinstance(content, dict) or content.get("format") != FORMAT:
        raise SaveError("The file is damaged or is not a saved game.")
    if content.get("version") != VERSION:
        raise SaveError("The file has the format of another version of the game.")
    if content.pop("sha256", None) != _digest(content):
        raise SaveError("The file is damaged: its content has changed.")
    # From here on the content is what a game wrote.
    setup = content["setup"]
    if setup["profile_id"] not in PROFILES:
        raise SaveError(f"This game has no profile named {setup['profile_id']!r}.")
    if content["code"] != RUNNING_CODE:
        raise SaveError(
            "The game was saved with different game code. "
            "Continue it with the version that saved it."
        )
    # JSON has only lists.
    seats, characters = tuple(setup["seats"]), tuple(setup["characters"])
    setup = Setup(**{**setup, "seats": seats, "characters": characters})
    return Save(setup, content["moves"], content["rngs"], content["state"])


@dataclass(frozen=True, slots=True)
class Replayed:
    """One command played again, for a client that tells what happened."""

    chooser: PlayerId | None  # None for a pass that was the only offer
    rolls: tuple[RollView, ...]  # the dice that were waiting at that choice
    events: Sequence[Event]


def replay(save: Save, table: Table) -> Iterator[Replayed]:
    """Bring a new table of the same setup to the saved point.

    The table is ready only when the iterator ends, because the final check comes
    last. Any difference raises SaveError.
    """
    for number, move in enumerate(save.moves, start=1):
        legal = table.game.legal_commands()
        matching = _matching_commands(table.game, move["command"])
        if move["actor"] != table.game.acting_seat or len(matching) != 1:
            raise SaveError(f"The game cannot be rebuilt: command {number} differs.")
        chooser = None if legal == [PassPriority()] else table.game.acting_seat
        rolls = table.game.pending_rolls()
        yield Replayed(chooser, rolls, table.play(table.game.acting_seat, matching[0]))
    if _digest(_summary(table.game)) != save.state:
        raise SaveError("The game cannot be rebuilt: its final state differs.")
    for seat, rng in table.rngs.items():
        rng.set_state(save.rngs[seat])
