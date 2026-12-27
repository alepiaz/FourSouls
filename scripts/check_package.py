"""Check that an installed wheel works away from the repository.

Run it with the Python of a clean environment that holds only the wheel and its
dependencies, from a directory outside the checkout:

    ENV/bin/python REPOSITORY/scripts/check_package.py REPOSITORY/dist/WHEEL

The checkout is only read, to compare its files with those of the wheel.
"""

import argparse
import importlib
import io
import json
import os
import runpy
import sys
import sysconfig
import tempfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("foursouls", "agents")
WORKERS = 4
# Answers typed to the CLI, and what a person must then read. When the answers
# end, the CLI quits. In the second game the bot moves before Bob can read.
SESSIONS = {
    "two people": (["", "2", "Ann", "", "Bob", "", "1", ""], "You are Ann"),
    "a bot seat": (["", "2", "Ann", "scoring", "Bob", "1"], "You are Bob"),
}


def folder_files(folder):
    """Return the content of every package file under a folder, by relative path."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for package in PACKAGES
        for path in sorted((folder / package).rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def wheel_files(wheel):
    with ZipFile(wheel) as archive:
        return {
            name: archive.read(name)
            for name in archive.namelist()
            if not name.endswith("/") and ".dist-info/" not in name
        }


def differences(expected, actual, place):
    """List the files that are missing, unexpected or changed in a place."""
    return [
        *(
            f"missing from {place}: {name}"
            for name in sorted(expected.keys() - actual.keys())
        ),
        *(
            f"unexpected in {place}: {name}"
            for name in sorted(actual.keys() - expected.keys())
        ),
        *(
            f"changed in {place}: {name}"
            for name in sorted(expected.keys() & actual.keys())
            if expected[name] != actual[name]
        ),
    ]


def module_names(files):
    """Name the modules of some files. Importing a __main__ would start a program."""
    paths = [Path(name).with_suffix("") for name in files if name.endswith(".py")]
    return [
        ".".join(path.parent.parts if path.name == "__init__" else path.parts)
        for path in paths
        if path.name != "__main__"
    ]


def foreign_modules(site):
    """List the loaded game modules that do not come from the installation."""
    return [
        f"imported from outside the installation: {name} ({module.__file__})"
        for name, module in sorted(sys.modules.items())
        if name.partition(".")[0] in PACKAGES
        and not (module.__file__ and Path(module.__file__).is_relative_to(site))
    ]


def play_cli(answers):
    """Run ``python -m foursouls.cli`` with typed answers and return its output.

    The game saves itself when it quits, so it gets a home folder of its own.
    """
    screen = io.StringIO()
    stdin, argv = sys.stdin, sys.argv
    sys.stdin, sys.argv = io.StringIO("\n".join(answers) + "\n"), ["foursouls.cli"]
    try:
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, HOME=home, USERPROFILE=home),
            redirect_stdout(screen),
        ):
            runpy.run_module("foursouls.cli", run_name="__main__")
    finally:
        sys.stdin, sys.argv = stdin, argv
    return screen.getvalue()


def cli_problems():
    problems = []
    for name, (answers, expected) in SESSIONS.items():
        screen = play_cli(answers)
        problems.extend(
            f"CLI with {name}: no {text!r} on the screen"
            for text in (expected, "Quit. Goodbye.")
            if text not in screen
        )
    return problems


def panel_game(seed):
    """Play one game of the fixed panel and return the fields it must match."""
    from foursouls import diagnostics

    summary = diagnostics.run_seed(
        seed, diagnostics.CAP, diagnostics.DEFAULT_PROFILE
    ).summary
    return {field: summary[field] for field in diagnostics.EXPECTED_FIELDS}


def panel_problems():
    from foursouls.diagnostics import EXPECTED_PANEL, SEEDS

    expected = json.loads(EXPECTED_PANEL.read_text(encoding="utf-8"))
    with ProcessPoolExecutor(WORKERS) as pool:
        actual = list(pool.map(panel_game, SEEDS))
    return [
        f"fixed panel, seed {game['seed']}: expected {row}, got {game}"
        for row, game in zip(expected, actual, strict=True)
        if row != game
    ]


def stop_on(problems):
    if problems:
        raise SystemExit("\n".join(["PACKAGE_FAILED", *problems]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    wheel = parser.parse_args(argv).wheel.resolve()
    if Path.cwd().is_relative_to(ROOT):
        raise SystemExit("Run this check from a directory outside the checkout")
    site = Path(sysconfig.get_path("purelib")).resolve()

    source, packed = folder_files(ROOT), wheel_files(wheel)
    stop_on(differences(source, packed, "the wheel"))
    stop_on(differences(packed, folder_files(site), "the installation"))
    for name in module_names(packed):
        importlib.import_module(name)
    stop_on(foreign_modules(site))
    print(f"{len(packed)} files match and every module loads from {site}")
    stop_on(cli_problems())
    print(f"The CLI starts with {' and with '.join(SESSIONS)}")
    stop_on(panel_problems())
    print("The fixed panel gives the expected games")
    print(f"PACKAGE_OK {sha256(wheel.read_bytes()).hexdigest()} {wheel.name}")


if __name__ == "__main__":
    main()
