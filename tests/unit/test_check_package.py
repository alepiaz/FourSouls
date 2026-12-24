"""The package check must notice a wheel that only works inside the repository."""

import json
import runpy
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

from foursouls.diagnostics import EXPECTED_PANEL

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_package.py"
CHECK = runpy.run_path(str(SCRIPT))
ROOT = CHECK["ROOT"]

FILES = {
    "agents/__init__.py": b"",
    "foursouls/__init__.py": b"",
    "foursouls/cli/__main__.py": b"main()",
    "foursouls/data/loot.yaml": b"cards: []",
    "foursouls/profiles.py": b"X = 1",
}


def write_wheel(path, files):
    with ZipFile(path, "w") as archive:
        archive.writestr("foursouls-0.0.1.dist-info/METADATA", "Name: foursouls")
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def test_a_wheel_with_every_file_has_no_differences(tmp_path):
    for name, content in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    cache = tmp_path / "foursouls" / "__pycache__"
    cache.mkdir()
    (cache / "profiles.cpython-312.pyc").write_bytes(b"cache")

    source = CHECK["folder_files"](tmp_path)
    packed = CHECK["wheel_files"](write_wheel(tmp_path / "a.whl", FILES))

    assert source == packed == FILES
    assert CHECK["differences"](source, packed, "the wheel") == []


@pytest.mark.parametrize("name", FILES)
def test_a_file_removed_from_the_wheel_is_reported(tmp_path, name):
    files = {key: content for key, content in FILES.items() if key != name}
    packed = CHECK["wheel_files"](write_wheel(tmp_path / "a.whl", files))

    assert CHECK["differences"](FILES, packed, "the wheel") == [
        f"missing from the wheel: {name}"
    ]


def test_extra_and_changed_files_are_reported():
    packed = {**FILES, "tests/__init__.py": b"", "foursouls/profiles.py": b"X = 2"}

    assert CHECK["differences"](FILES, packed, "the wheel") == [
        "unexpected in the wheel: tests/__init__.py",
        "changed in the wheel: foursouls/profiles.py",
    ]


def test_every_module_is_imported_except_the_ones_that_start_a_program():
    assert CHECK["module_names"](FILES) == ["agents", "foursouls", "foursouls.profiles"]


def test_modules_of_the_repository_are_foreign_to_an_installation(tmp_path):
    __import__("foursouls.profiles")

    assert CHECK["foreign_modules"](ROOT) == []
    foreign = CHECK["foreign_modules"](tmp_path)
    assert len(foreign) == sum(
        name.partition(".")[0] in CHECK["PACKAGES"] for name in sys.modules
    )
    assert any("foursouls.profiles (" in line for line in foreign)


def test_a_module_without_a_file_is_foreign(monkeypatch):
    # A leftover folder of the repository can be imported as an empty package.
    empty = type(sys)("agents.leftover")
    empty.__file__ = None
    monkeypatch.setitem(sys.modules, "agents.leftover", empty)

    assert CHECK["foreign_modules"](ROOT) == [
        "imported from outside the installation: agents.leftover (None)"
    ]


def test_the_cli_sessions_reach_a_person_and_quit(home):
    stdin, argv = sys.stdin, sys.argv

    assert CHECK["cli_problems"]() == []
    assert list(home.iterdir()) == []  # they keep no saved game
    assert (sys.stdin, sys.argv) == (stdin, argv)


def test_a_cli_that_shows_nothing_is_reported(monkeypatch):
    monkeypatch.setattr("foursouls.cli.app.main", lambda: None)

    problems = CHECK["cli_problems"]()

    assert len(problems) == 4
    assert "CLI with a bot seat: no 'You are Bob' on the screen" in problems


def test_a_changed_panel_game_is_reported(monkeypatch):
    class Pool:
        def __init__(self, workers):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *error):
            return False

        def map(self, play, seeds):
            rows = [dict(row) for row in expected]
            rows[3]["commands"] += 1
            return rows

    expected = json.loads(EXPECTED_PANEL.read_text(encoding="utf-8"))
    monkeypatch.setitem(
        CHECK["panel_problems"].__globals__, "ProcessPoolExecutor", Pool
    )

    problems = CHECK["panel_problems"]()

    assert len(problems) == 1
    assert problems[0].startswith("fixed panel, seed 3: expected ")


def test_a_panel_game_has_the_expected_values():
    first = json.loads(EXPECTED_PANEL.read_text(encoding="utf-8"))[0]
    assert CHECK["panel_game"](0) == first


def test_the_check_refuses_to_start_inside_the_checkout(monkeypatch):
    monkeypatch.chdir(ROOT / "scripts")

    with pytest.raises(SystemExit, match="outside the checkout"):
        CHECK["main"](["any.whl"])


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """Run the check on a wheel and on an installation in a folder of its own."""
    wheel, site = tmp_path / "a.whl", (tmp_path / "site").resolve()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sysconfig.get_path", lambda name: str(site))
    steps = CHECK["main"].__globals__
    # These tests import the game from the repository, so only the folder is checked.
    monkeypatch.setitem(
        steps, "foreign_modules", lambda folder: [] if folder == site else ["wrong"]
    )
    monkeypatch.setitem(steps, "panel_problems", list)

    def check(*, not_packed=None, not_installed=None, **replaced):
        files = CHECK["folder_files"](ROOT)
        files.pop(not_packed, None)
        write_wheel(wheel, files)
        files.pop(not_installed, None)
        for name, content in files.items():
            path = site / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        for name, step in replaced.items():
            monkeypatch.setitem(steps, name, step)
        CHECK["main"]([str(wheel)])

    return check


def test_the_check_passes_and_prints_the_hash_of_the_wheel(installed, capsys, tmp_path):
    installed()

    digest = CHECK["sha256"]((tmp_path / "a.whl").read_bytes()).hexdigest()
    assert capsys.readouterr().out.endswith(f"PACKAGE_OK {digest} a.whl\n")


@pytest.mark.parametrize(
    ("removed", "place"),
    [
        pytest.param("not_packed", "the wheel", id="wheel"),
        pytest.param("not_installed", "the installation", id="installation"),
    ],
)
def test_the_check_fails_when_a_file_is_removed(installed, removed, place):
    name = "foursouls/data/loot.yaml"

    with pytest.raises(SystemExit) as stopped:
        installed(**{removed: name})

    assert str(stopped.value) == f"PACKAGE_FAILED\nmissing from {place}: {name}"


@pytest.mark.parametrize("step", ["foreign_modules", "cli_problems", "panel_problems"])
def test_the_check_fails_when_a_step_finds_a_problem(installed, step):
    with pytest.raises(SystemExit, match="PACKAGE_FAILED\na defect"):
        installed(**{step: lambda *args: ["a defect"]})


def test_the_check_imports_every_module(installed):
    with pytest.raises(ModuleNotFoundError, match="absent"):
        installed(module_names=lambda files: ["foursouls.absent"])
