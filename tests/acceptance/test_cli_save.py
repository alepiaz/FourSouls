"""R17 and R18.6: a CLI game saves itself and goes on as if never stopped."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import foursouls
import foursouls.saves as saves_module
from agents.registry import POLICIES
from foursouls.cli import app
from foursouls.diagnostics import _digest, _summary
from foursouls.engine.rng import RNG
from foursouls.profiles import MIXED_EDITION_DEMO_3C, build_game
from foursouls.saves import code_fingerprint
from foursouls.scenario import _matching_commands

ROOT = Path(foursouls.__file__).parents[1]
# Short games, so that several of them can be played to the end.
BOT_TABLE = ["", "2", "Ann", "", "Bot", "scoring", "3"]
PEOPLE = ["", "2", "Ann", "", "Ben", "", "11"]
THREE_SEATS = ["", "3", "Ann", "", "Bot", "scoring", "Cat", "", "3"]


class Player:
    """Answers the setup, then plays every human seat and quits at one prompt."""

    def __init__(self, monkeypatch, answers=(), *, quit_at=None):
        self.answers, self.quit_at = list(answers), quit_at
        self.views, self.asked, self.tables, self.shown = [], [], [], []
        new_table = app.new_table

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
        monkeypatch.setattr(app, "new_table", recorded)

    def input(self, prompt=""):
        self.asked.append(prompt)
        if prompt.startswith("Pass the terminal to "):
            return ""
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
    """Quit a game and move its file to a path."""
    player = start(monkeypatch, answers, quit_at=quit_at)
    shutil.move(player.tables[0].path, path)
    return player


def saves(home):
    folder = home / ".foursouls" / "saves"
    return sorted(folder.iterdir()) if folder.exists() else []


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


def test_a_game_with_chosen_characters_goes_on_after_a_load(monkeypatch, tmp_path):
    answers = ["2", "2", "Ann", "", "3", "Bot", "scoring", "11"]
    first = saved(monkeypatch, tmp_path / "trial.json", answers, quit_at=40)
    setup = first.tables[0].setup
    assert setup.profile_id == "base-game-v2-trial"
    assert setup.characters[0] == "JUDAS" != setup.characters[1]
    second = load(monkeypatch, tmp_path / "trial.json", quit_at=0)
    assert second.tables[0].setup == setup
    assert second.views[0] == first.views[-1]
    assert second.digest == first.digest


def test_loading_gives_the_saved_state_and_bot_rngs(monkeypatch, tmp_path):
    path = tmp_path / "game.json"
    first = saved(monkeypatch, path, quit_at=60)
    before = path.read_bytes()
    second = load(monkeypatch, path, quit_at=0)
    assert second.digest == first.digest
    (rng,), (loaded,) = (p.tables[0].rngs.values() for p in (first, second))
    assert loaded.get_state() == rng.get_state()
    # The bot had drawn numbers, so a fresh RNG would not do.
    assert rng.get_state() != RNG(rng.seed).get_state()
    assert path.read_bytes() == before


def test_each_person_gets_only_their_own_view_after_a_load(
    monkeypatch, tmp_path, capsys
):
    path = tmp_path / "game.json"
    whole = start(monkeypatch, THREE_SEATS, quit_at=60)
    stop = next(i for i, view in enumerate(whole.views) if view.viewer == "Cat")
    saved(monkeypatch, path, THREE_SEATS, stop)
    capsys.readouterr()
    rest = load(monkeypatch, path, quit_at=60 - stop)
    # The terminal asks for Cat before it shows anything.
    assert rest.asked[0].startswith("Pass the terminal to Cat.")
    assert rest.views == whole.views[stop:]
    shown = capsys.readouterr().out
    assert shown.index("\x1b[2J") < shown.index("You are Cat")
    assert "You are" not in shown[: shown.index("\x1b[2J")]


def new_turns(player):
    """Return the first prompt of each turn after the first one."""
    turns = [view.turn for view in player.views]
    return [i for i in range(1, len(turns)) if turns[i] != turns[i - 1]]


def stop_with(monkeypatch, error, prompt):
    """Raise an error at a prompt, instead of an answer."""
    choose = Player.choose

    def stop(self, view, *, debug=False):
        if len(self.views) == prompt:
            raise error
        return choose(self, view, debug=debug)

    monkeypatch.setattr(Player, "choose", stop)


@pytest.mark.parametrize("answers", [BOT_TABLE, PEOPLE], ids=["bot", "people"])
def test_the_game_is_saved_at_the_end_of_every_turn(monkeypatch, home, answers):
    written = []
    write = app.write_save

    def recorded(table, path):
        write(table, path)
        written.append((path, len(table.moves)))

    monkeypatch.setattr(app, "write_save", recorded)
    player = start(monkeypatch, answers)
    (table,) = player.tables
    ends, game = [], app.new_table(table.setup).game
    for number, move in enumerate(table.moves, start=1):
        turn = game.state.turn_number
        (command,) = _matching_commands(game, move["command"])
        game.step(command, actor=move["actor"])
        if game.state.turn_number != turn:
            ends.append(number)
    # The turns of the bot count too, and one game keeps one file.
    assert len(ends) > 5
    assert [moves for _, moves in written] == ends
    assert {path for path, _ in written} == {table.path}
    assert saves(home) == [table.path]


def test_a_closed_terminal_loses_only_the_turn_in_progress(monkeypatch, home):
    whole = start(monkeypatch, BOT_TABLE)
    whole.tables[0].path.unlink()
    turn = new_turns(whole)[2]
    assert whole.views[turn + 1].turn == whole.views[turn].turn
    with monkeypatch.context() as patch, pytest.raises(SystemError):
        stop_with(patch, SystemError(), turn + 1)
        start(patch, BOT_TABLE)
    (path,) = saves(home)
    rest = load(monkeypatch, path)
    assert rest.views == whole.views[turn:]
    assert rest.digest == whole.digest


def test_the_program_names_the_file_and_says_how_to_continue(monkeypatch, home, capsys):
    first = start(monkeypatch, BOT_TABLE, quit_at=3)
    shown = capsys.readouterr().out
    assert not any("name (" in ask or "Replace" in ask for ask in first.asked)
    path = first.tables[0].path
    assert saves(home) == [path]
    assert "they reveal the hidden cards" in shown
    assert f'python -m foursouls.cli --load "{path}"' in shown
    assert "Quit. Goodbye." in shown


def test_only_the_player_may_read_a_save(monkeypatch, home):
    modes, create = [], os.open

    def recorded(path, flags, mode=0o777, **options):
        modes.append(mode)
        return create(path, flags, mode, **options)

    monkeypatch.setattr("foursouls.saves.os.open", recorded)
    start(monkeypatch, BOT_TABLE, quit_at=3)
    (path,) = saves(home)
    assert modes == [0o600]
    if os.name != "nt":  # Windows takes the permissions of the folder
        assert path.stat().st_mode & 0o777 == 0o600


def test_two_games_of_the_same_second_have_their_own_files(monkeypatch, home):
    class Stopped(saves_module.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 24, 18, 5, 9)

    monkeypatch.setattr(saves_module, "datetime", Stopped)
    for quit_at in (3, 4, 5):
        start(monkeypatch, BOT_TABLE, quit_at=quit_at)
    names = [path.name for path in saves(home)]
    assert names == [f"2026-12-24_18-05-09{end}.json" for end in ("", "_2", "_3")]


def test_a_loaded_game_keeps_its_file(monkeypatch, home, tmp_path):
    path = tmp_path / "game.json"
    saved(monkeypatch, path)
    before = path.read_bytes()
    monkeypatch.chdir(tmp_path)
    rest = load(monkeypatch, "game.json", quit_at=30)
    assert rest.tables[0].path == path.resolve()
    assert path.read_bytes() != before
    assert saves(home) == []
    assert load(monkeypatch, path, quit_at=0).digest == rest.digest


def test_a_failed_save_is_told_and_the_game_goes_on(monkeypatch, tmp_path, capsys):
    path = tmp_path / "game.json"
    saved(monkeypatch, path)
    before = path.read_bytes()
    capsys.readouterr()

    def full(*_args):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr("foursouls.saves.os.replace", full)
        rest = load(patch, path, quit_at=30)
    assert len(rest.views) == 31
    turns, end = capsys.readouterr().out.rsplit("\x1b[2J", 1)
    assert "The game was not saved: disk full" in turns
    # The old save is still good, and the person learns where it is.
    assert "The game was not saved: disk full" in end
    assert f'--load "{path}"' in end
    assert path.read_bytes() == before
    assert [item.name for item in tmp_path.iterdir()] == ["game.json"]


@pytest.fixture
def closed_folder(tmp_path):
    """A folder with a saved game, where no other file can be created."""
    folder = tmp_path / "closed"
    folder.mkdir()

    def permissions(windows, mode):
        if os.name == "nt":
            command = ["icacls", str(folder), *windows]
            subprocess.run(command, check=True, capture_output=True)
        else:
            folder.chmod(mode)

    everyone = "*S-1-1-0"
    yield folder, lambda: permissions(("/deny", f"{everyone}:(WD,AD)"), 0o500)
    permissions(("/remove:d", everyone), 0o700)


def test_a_folder_that_takes_no_files_does_not_stop_the_game(
    monkeypatch, capsys, closed_folder
):
    folder, close = closed_folder
    path = folder / "game.json"
    saved(monkeypatch, path)
    before = path.read_bytes()
    close()
    capsys.readouterr()
    rest = load(monkeypatch, path, quit_at=30)
    assert rest.views[-1].turn > rest.views[0].turn
    assert "The game was not saved: [Errno 13]" in capsys.readouterr().out
    assert path.read_bytes() == before


def test_a_file_that_was_never_written_is_not_named(monkeypatch, home, capsys):
    def full(*_args):
        raise OSError("disk full")

    monkeypatch.setattr("foursouls.saves.os.replace", full)
    start(monkeypatch, BOT_TABLE, quit_at=30)
    shown = capsys.readouterr().out
    assert "The game was not saved: disk full" in shown
    assert "--load" not in shown
    assert saves(home) == []


def test_a_later_save_ends_the_warning(monkeypatch, capsys):
    replace, calls = os.replace, []

    def full_once(*args):
        calls.append(args)
        if len(calls) == 1:
            raise OSError("disk full")
        replace(*args)

    monkeypatch.setattr("foursouls.saves.os.replace", full_once)
    player = start(monkeypatch, BOT_TABLE)
    shown = capsys.readouterr().out
    assert 0 < shown.count("disk full") < len(player.views) / 2
    assert player.tables[0].path.exists()


def test_a_game_goes_on_without_a_home_folder(monkeypatch, capsys):
    def homeless(_path):
        raise RuntimeError("no home folder")

    monkeypatch.setattr(Path, "expanduser", homeless)
    player = start(monkeypatch, BOT_TABLE, quit_at=30)
    assert len(player.views) == 31
    shown = capsys.readouterr().out
    assert "The game was not saved: no home folder" in shown
    assert "--load" not in shown


def test_interrupting_keeps_the_last_save(monkeypatch, home, capsys):
    whole = start(monkeypatch, BOT_TABLE)
    whole.tables[0].path.unlink()
    with monkeypatch.context() as patch:
        stop_with(patch, KeyboardInterrupt(), new_turns(whole)[2] + 1)
        player = Player(patch, BOT_TABLE)
        app.main([])
    (path,) = saves(home)
    end = capsys.readouterr().out[-400:]
    assert f'--load "{path}"' in end
    assert "Interrupted. Goodbye." in end
    assert len(json.loads(path.read_text())["moves"]) < len(player.tables[0].moves)


def test_a_save_is_not_written_among_the_code(monkeypatch):
    table = start(monkeypatch, BOT_TABLE, quit_at=3).tables[0]
    inside = ROOT / "foursouls" / "data" / "game.json"
    with pytest.raises(ValueError, match="choose a folder outside the code"):
        saves_module.write_save(table, inside)
    assert not inside.exists()


def test_a_game_built_from_code_is_not_saved(monkeypatch, home, capsys):
    player = Player(monkeypatch, quit_at=60)
    app.run(build_game(MIXED_EDITION_DEMO_3C, ["Ann", "Ben"], seed=0))
    assert player.views[-1].turn > player.views[0].turn
    assert saves(home) == []
    assert "--load" not in capsys.readouterr().out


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


KEEP = ("SYSTEMROOT", "TEMP", "HOME", "USERPROFILE")


def run_copy(copy, *args):
    """Run Python on a copy of the code, where Git cannot be found."""
    keep = {k: v for k, v in os.environ.items() if k in KEEP}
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

answers = iter(["", "2", "Ann", "", "Bot", "scoring", "3", "q"])
menu = app.prompt_action

def choose(*args, **options):
    with pathlib.Path("foursouls/data/loot.yaml").open("a") as rules:
        rules.write("# another rule\\n")
    return menu(*args, **options)

builtins.input = lambda prompt="": next(answers)
app.prompt_action = choose
app.main([])
"""


def test_a_save_belongs_to_the_code_that_played_it(home, tmp_path):
    copy = copy_of_the_code(tmp_path)
    rules = copy / "foursouls" / "data" / "loot.yaml"
    before = rules.read_bytes()
    played = run_copy(copy, "-c", UPDATED_DURING_THE_GAME)
    assert played.stderr == ""
    (path,) = saves(home)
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
