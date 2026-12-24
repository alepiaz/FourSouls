"""R17 and R18.6: a CLI game is saved, loaded and continued as if never stopped."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import foursouls
from agents.registry import POLICIES
from foursouls.cli import app
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.rng import RNG
from foursouls.profiles import MIXED_EDITION_DEMO_3C, build_game
from foursouls.saves import code_fingerprint

ROOT = Path(foursouls.__file__).parents[1]
# Short games, so that several of them can be played to the end.
BOT_TABLE = ["2", "Ann", "", "Bot", "scoring", "3"]
PEOPLE = ["2", "Ann", "", "Ben", "", "11"]
THREE_SEATS = ["3", "Ann", "", "Bot", "scoring", "Cat", "", "3"]


class Player:
    """Answers the setup, then plays every human seat and quits at one prompt."""

    def __init__(self, monkeypatch, answers=(), *, quit_at=None, save_as=()):
        self.answers, self.quit_at = list(answers), quit_at
        self.save_as, self.views, self.asked = list(save_as), [], []
        self.tables, self.shown = [], []
        new_table = app._new_table

        def recorded(setup):
            self.tables.append(new_table(setup))
            return self.tables[-1]

        display = app.display_events

        def shown(events, *, debug=False, pending=()):
            self.shown.append((tuple(events), tuple(pending)))
            display(events, debug=debug, pending=pending)

        monkeypatch.setattr(app, "display_events", shown)
        monkeypatch.setattr("builtins.input", self.input)
        monkeypatch.setattr(app, "prompt_action", self.choose)
        monkeypatch.setattr(app, "_new_table", recorded)

    def input(self, prompt=""):
        self.asked.append(prompt)
        if prompt.startswith("Pass the terminal to "):
            return ""
        if prompt.startswith(("File name", "  Replace")):
            return self.save_as.pop(0)
        return self.answers.pop(0)

    def choose(self, view, *, debug=False):
        self.views.append(view)
        if len(self.views) - 1 == self.quit_at:
            return None
        command = POLICIES["combat"](RNG(0))(view)
        return next(action for action in view.actions if action.command == command)

    @property
    def digest(self):
        return _digest(_summary(self.tables[-1].game))


def start(monkeypatch, answers, **options):
    with monkeypatch.context() as patch:
        player = Player(patch, answers, **options)
        app.run()
    return player


def load(monkeypatch, path, **options):
    with monkeypatch.context() as patch:
        player = Player(patch, **options)
        app.main(["--load", str(path)])
    return player


def saved(monkeypatch, path, answers=BOT_TABLE, quit_at=5):
    return start(monkeypatch, answers, quit_at=quit_at, save_as=[str(path)])


def prompts(views, wanted):
    """Return the first and last prompt of a kind."""
    found = [index for index, view in enumerate(views) if wanted(view)]
    assert found
    return {found[0], found[-1]}


@pytest.mark.parametrize("answers", [BOT_TABLE, PEOPLE], ids=["bot", "people"])
def test_a_resumed_game_goes_on_like_one_never_stopped(monkeypatch, tmp_path, answers):
    whole = start(monkeypatch, answers)
    assert whole.tables[0].game.game_over
    rolls = prompts(whole.views[:-1], lambda view: view.rolls)
    stops = {
        0,
        *(index + 1 for index in rolls),  # a die that may be gone by now
        *prompts(whole.views, lambda view: view.decision is not None),
        *prompts(whole.views, lambda view: view.stack and view.decision is None),
    }
    for stop in sorted(stops):
        path = tmp_path / f"{stop}.json"
        first = saved(monkeypatch, path, answers, stop)
        rest = load(monkeypatch, path)
        # The same screen comes back, with the events the person had yet to read.
        assert rest.views[0] == first.views[-1] == whole.views[stop]
        assert rest.views[:40] == whole.views[stop : stop + 40]
        assert rest.shown[:40] == whole.shown[stop : stop + 40]
        assert rest.digest == whole.digest
        assert rest.tables[0].moves == whole.tables[0].moves


def test_loading_gives_the_saved_state_and_bot_rngs(monkeypatch, tmp_path):
    path = tmp_path / "game.json"
    first = saved(monkeypatch, path, quit_at=60)
    second = load(monkeypatch, path, quit_at=0, save_as=[str(tmp_path / "again")])
    assert second.digest == first.digest
    (rng,), (loaded,) = (p.tables[0].rngs.values() for p in (first, second))
    assert loaded.get_state() == rng.get_state()
    # The bot had drawn numbers, so a fresh RNG would not do.
    assert rng.get_state() != RNG(rng.seed).get_state()
    assert (tmp_path / "again").read_bytes() == path.read_bytes()


def test_each_person_gets_only_their_own_view_after_a_load(
    monkeypatch, tmp_path, capsys
):
    path = tmp_path / "game.json"
    whole = start(monkeypatch, THREE_SEATS, quit_at=60, save_as=[""])
    stop = next(i for i, view in enumerate(whole.views) if view.viewer == "Cat")
    saved(monkeypatch, path, THREE_SEATS, stop)
    capsys.readouterr()
    rest = load(monkeypatch, path, quit_at=60 - stop, save_as=[""])
    # The terminal asks for Cat before it shows anything.
    assert rest.asked[0].startswith("Pass the terminal to Cat.")
    assert rest.views == whole.views[stop:]
    shown = capsys.readouterr().out
    assert shown.index("\x1b[2J") < shown.index("You are Cat")
    assert "You are" not in shown[: shown.index("\x1b[2J")]


def test_saving_warns_and_never_replaces_a_file_unasked(monkeypatch, tmp_path, capsys):
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    old.write_text("mine")
    answers = [str(tmp_path / "missing" / "x"), "a\0b", str(old), "", str(new)]
    start(monkeypatch, BOT_TABLE, quit_at=3, save_as=answers)
    shown = capsys.readouterr().out
    assert "it reveals the hidden cards" in shown
    assert "The game was not saved" in shown
    assert f'--load "{new}"' in shown
    assert old.read_text() == "mine"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["new.json", "old.json"]
    start(monkeypatch, BOT_TABLE, quit_at=3, save_as=[str(old), "yes"])
    assert old.read_bytes() == new.read_bytes()


def test_a_failed_write_keeps_the_previous_save(monkeypatch, tmp_path):
    path = tmp_path / "game.json"
    saved(monkeypatch, path)
    before = path.read_bytes()

    def full(*_args):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr("foursouls.saves.os.replace", full)
        start(patch, BOT_TABLE, quit_at=9, save_as=[str(path), "y", ""])
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_a_save_is_not_written_among_the_code(monkeypatch, tmp_path, capsys):
    inside, path = ROOT / "foursouls" / "data" / "game.json", tmp_path / "game.json"
    start(monkeypatch, BOT_TABLE, quit_at=3, save_as=[str(inside), str(path)])
    assert "choose a folder outside the code" in capsys.readouterr().out
    assert not inside.exists()
    assert path.exists()


def test_quitting_without_a_name_saves_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    start(monkeypatch, BOT_TABLE, quit_at=3, save_as=[""])
    assert "Quit. Goodbye." in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_a_game_built_from_code_is_not_offered_a_save(monkeypatch):
    player = Player(monkeypatch, quit_at=0)
    app.run(build_game(MIXED_EDITION_DEMO_3C, ["Ann", "Ben"], seed=0))
    assert not any(ask.startswith("File name") for ask in player.asked)


def signed(content, **changes):
    """Write a changed save with a valid checksum, as another program could."""
    body = {**content, **changes}
    del body["sha256"]
    return json.dumps({**body, "sha256": _digest(body)})


BROKEN = {
    "empty": (lambda text, _: "", "damaged or is not a saved game"),
    "cut": (lambda text, _: text[: len(text) // 2], "damaged or is not a saved game"),
    "other file": (lambda *_: '{"version": 1}', "damaged or is not a saved game"),
    "too deep": (lambda *_: "[" * 200_000, "damaged or is not a saved game"),
    "changed": (lambda text, _: text.replace("Ann", "Eve"), "its content has changed"),
    "format": (lambda _, save: signed(save, version=2), "another version of the game"),
    "profile": (
        lambda _, save: signed(save, setup={**save["setup"], "profile_id": "x"}),
        "no profile named 'x'",
    ),
    "code": (lambda _, save: signed(save, code="0" * 64), "different game code"),
    "later code": (
        lambda _, save: signed(save, code="0", setup={**save["setup"], "timer": 1}),
        "different game code",
    ),
    "command": (
        lambda _, save: signed(save, moves=[*save["moves"][:4], save["moves"][0]] * 2),
        "cannot be rebuilt: command",
    ),
    "state": (
        lambda _, save: signed(save, moves=save["moves"][:-1]),
        "its final state differs",
    ),
}


@pytest.mark.parametrize("name", BROKEN)
def test_a_file_that_does_not_fit_is_refused_before_any_view(
    monkeypatch, tmp_path, capsys, name
):
    path = tmp_path / "game.json"
    saved(monkeypatch, path)
    change, reason = BROKEN[name]
    text = path.read_text()
    path.write_text(change(text, json.loads(text)))
    capsys.readouterr()
    with pytest.raises(SystemExit) as refused:
        load(monkeypatch, path)
    assert refused.value.code == 2
    shown = capsys.readouterr()
    assert shown.out == ""
    assert reason in shown.err
    assert len(shown.err.splitlines()) == 1


def test_a_missing_file_is_refused(monkeypatch, tmp_path, capsys):
    with pytest.raises(SystemExit):
        load(monkeypatch, tmp_path / "none.json")
    assert "cannot be read" in capsys.readouterr().err


def copy_of_the_code(tmp_path):
    copy = tmp_path / "copy"
    for package in ("agents", "foursouls"):
        skip = shutil.ignore_patterns("__pycache__")
        shutil.copytree(ROOT / package, copy / package, ignore=skip)
    return copy


def run_copy(copy, *args):
    """Run Python on a copy of the code, where Git cannot be found."""
    keep = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "TEMP")}
    return subprocess.run(
        [sys.executable, *args],
        cwd=copy,
        env={**keep, "PATH": "", "PYTHONUTF8": "1"},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def test_other_code_is_recognised_without_git(monkeypatch, tmp_path):
    path = tmp_path / "game.json"
    saved(monkeypatch, path)
    copy = copy_of_the_code(tmp_path)
    # Git may change line ends at checkout: that is still the same code.
    rules = copy / "foursouls" / "data" / "loot.yaml"
    text = rules.read_bytes()
    unix = text.replace(b"\r\n", b"\n")
    rules.write_bytes(unix if text != unix else unix.replace(b"\n", b"\r\n"))
    load_it = ("-m", "foursouls.cli", "--load", str(path))
    same = run_copy(copy, *load_it)
    assert (same.returncode, same.stderr) == (0, "")
    assert "You are Ann" in same.stdout
    rules.write_bytes(unix + b"# another rule\n")
    other = run_copy(copy, *load_it)
    assert (other.returncode, other.stdout) == (2, "")
    assert "different game code" in other.stderr


# Plays in a copy of the code and changes a rule while the game is open.
UPDATED_DURING_THE_GAME = """
import builtins, pathlib, sys
from foursouls.cli import app

answers = iter(["2", "Ann", "", "Bot", "scoring", "3", "q", sys.argv[1]])

def answer(prompt=""):
    if prompt.startswith("File name"):
        with pathlib.Path("foursouls/data/loot.yaml").open("a") as rules:
            rules.write("# another rule\\n")
    return next(answers)

builtins.input = answer
app.main([])
"""


def test_a_save_belongs_to_the_code_that_played_it(tmp_path):
    path = tmp_path / "game.json"
    copy = copy_of_the_code(tmp_path)
    rules = copy / "foursouls" / "data" / "loot.yaml"
    before = rules.read_bytes()
    played = run_copy(copy, "-c", UPDATED_DURING_THE_GAME, str(path))
    assert "Saved." in played.stdout
    assert rules.read_bytes() != before
    load_it = ("-m", "foursouls.cli", "--load", str(path))
    updated = run_copy(copy, *load_it)
    assert (updated.returncode, updated.stdout) == (2, "")
    assert "different game code" in updated.stderr
    rules.write_bytes(before)
    assert "You are Ann" in run_copy(copy, *load_it).stdout


def test_the_fingerprint_does_not_depend_on_the_place(monkeypatch, tmp_path):
    before = code_fingerprint()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_SHA", "0" * 40)
    assert code_fingerprint() == before
