"""Tests of verify.py on a small repository that copies the shape of the game's."""

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

VERIFY = Path(__file__).with_name("verify.py")

QUALITY = '''
import json, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/quality"
def run(module, *args, allowed=(0,)):
    raise SystemExit("the split call must replace this one")
def main():
    REPORT.mkdir(parents=True, exist_ok=True)
    assert Path.cwd() == ROOT
    static = ROOT / "static-fails"
    if static.exists():
        beats = ROOT.parent / "beats"
        for _ in range(600 if (ROOT / "foursouls/beat.py").exists() else 0):
            if list(beats.glob("test-*")) and list(beats.glob("panel-*")):
                break
            time.sleep(0.05)
        raise SystemExit(static.read_text())
    print(run("pytest", "--cov", "--cov-report=json:reports/quality/coverage.json"))
    totals = json.loads((REPORT / "coverage.json").read_text())["totals"]
    bands = {"line": [totals["covered_lines"], totals["num_statements"]]}
    (REPORT / "ratchet.json").write_text(json.dumps({"coverage": bands}))
    if (ROOT / "ratchet-fails").exists():
        raise SystemExit("coverage fell")
'''

DIAGNOSTICS = '''
import argparse, json, sys
from pathlib import Path
from foursouls.game import commands
parser = argparse.ArgumentParser()
parser.add_argument("--seed", type=int, action="append")
parser.add_argument("--profile", default="demo")
parser.add_argument("--output", type=Path)
args = parser.parse_args()
rows = [{"seed": seed, "commands": commands(seed), "trace_sha256": f"t{commands(seed)}",
         "final_sha256": "f", "outcome": "win", "winner": f"P{seed % 2 + 1}"} for seed in args.seed]
args.output.mkdir(parents=True)
split = Path(__file__).with_name("diverges").exists() and args.seed == [4]
report = {"results": rows, "divergences": [{"seed": 4}] if split else []}
(args.output / "report.json").write_text(json.dumps(report))
sys.exit(int(split))
'''

# A process that shows it is alive: its file grows, for ten seconds at most.
BEAT = '''
import os, sys, time
from pathlib import Path
BEATS = Path(__file__).resolve().parents[2] / "beats"
def beat(name):
    BEATS.mkdir(exist_ok=True)
    for _ in range(200):
        with (BEATS / f"{name}-{os.getpid()}").open("a") as file:
            file.write(".")
        time.sleep(0.05)
if __name__ == "__main__":
    beat(sys.argv[1])
'''


def panel(changed=()):
    """The expected values that the small repository commits."""
    rows = [{"seed": seed, "commands": 100 + seed + (seed in changed), "winner": f"P{seed % 2 + 1}",
             "trace_sha256": f"t{100 + seed + (seed in changed)}", "final_sha256": "f"}
            for seed in range(20)]
    return json.dumps(rows)


FILES = {
    ".gitignore": "__pycache__/\nreports/\n",
    "pyproject.toml": '[tool.coverage.run]\nsource = ["foursouls"]\nbranch = true\n'
    '[tool.pytest.ini_options]\npythonpath = ["."]\naddopts = "-q --import-mode=importlib"\n',
    "scripts/quality.py": QUALITY,
    "foursouls/__init__.py": "",
    "foursouls/diagnostics.py": DIAGNOSTICS,
    "foursouls/data/fixed_panel.json": panel(),
    "foursouls/game.py": "def commands(seed):\n    if seed < 0:\n        return 0\n    return 100 + seed\n",
    "tests/test_one.py": "from foursouls.game import commands\ndef test_a():\n    assert commands(1) == 101\n",
    "tests/deep/test_two.py": "import pytest\nfrom foursouls.game import commands\n"
    "@pytest.mark.parametrize('n', [1, 2])\ndef test_b(n):\n    assert commands(-n) == 0\n"
    "@pytest.mark.skip\ndef test_c():\n    pass\n",
}


class VerifyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name, "repo")
        self.out = Path(folder.name, "out")
        self.root.mkdir()
        self.git("init", "-q")
        self.base = self.commit(FILES)

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        command = ["git", "-C", str(self.root), *identity, *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def verify(self, *options):
        command = [sys.executable, str(VERIFY), str(self.root), self.base, str(self.out), *options]
        # Another folder than the repository: the script must not depend on it.
        done = subprocess.run(command, capture_output=True, text=True, cwd=self.root.parent)
        return done, json.loads(done.stdout) if done.stdout else None

    def test_a_good_candidate_passes_with_every_test_counted(self):
        head = self.commit({"notes.md": "x"})
        done, result = self.verify()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual((result["head"], result["base"]), (head, self.base))
        self.assertEqual(result["tests"], {"collected": 4, "passed": 3, "skipped": 1})
        # Each part covers one branch: together they cover the whole function.
        self.assertEqual(json.loads((self.root / "reports/quality/coverage.json").read_text())
                         ["files"][str(Path("foursouls/game.py"))]["summary"]["missing_lines"], 0)
        panel = result["panel"]["default"]
        self.assertEqual((panel["commands"], panel["winners"]), (2190, {"P1": 10, "P2": 10}))
        self.assertEqual((panel["digest"], panel["changed_seeds"]), (panel["base_digest"], []))
        saved = json.loads((self.out / head / "verification.json").read_text())
        self.assertEqual(saved, result)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_changed_panel_fails_unless_it_is_expected(self):
        change = FILES["foursouls/game.py"].replace("return 100 + seed", "return 100 + seed + (seed == 7)")
        self.commit({"foursouls/game.py": change, "foursouls/data/fixed_panel.json": panel([7])})
        done, result = self.verify()
        self.assertEqual(done.returncode, 1)
        self.assertEqual(result["panel"]["default"]["changed_seeds"], [7])
        self.assertEqual(result["failures"], ["panel default differs from the base: seeds [7]"])
        done, result = self.verify("--expect-panel-change")  # reuses the base panel
        self.assertEqual((done.returncode, result["panel"]["default"]["changed_seeds"]), (0, [7]))

    def test_the_expected_panel_must_match_the_candidate(self):
        # One process for each seed: the game's own comparison never runs.
        wrong = "panel default: seeds [7] differ from foursouls/data/fixed_panel.json, so CI will fail"
        change = FILES["foursouls/game.py"].replace("return 100 + seed", "return 100 + seed + (seed == 7)")
        self.commit({"foursouls/game.py": change})
        done, result = self.verify("--expect-panel-change", "--profile", "default", "--profile", "other")
        self.assertEqual((done.returncode, result["failures"]), (1, [wrong]))
        self.commit({"foursouls/game.py": FILES["foursouls/game.py"],
                     "foursouls/data/fixed_panel.json": panel([7])})
        done, result = self.verify()
        self.assertEqual((done.returncode, result["failures"]), (1, [wrong]))
        (self.root / "foursouls/data/fixed_panel.json").unlink()
        self.commit({})
        done, result = self.verify()
        self.assertEqual((done.returncode, result["failures"]),
                         (1, ["panel default: foursouls/data/fixed_panel.json is missing"]))

    def test_every_kind_of_failure_is_reported(self):
        self.commit({
            "tests/test_bad.py": "def test_bad():\n    assert 'broken' == 'fixed'\n",
            "foursouls/diverges": "",
        })
        done, result = self.verify("--profile", "default", "--profile", "other")
        self.assertEqual(done.returncode, 1)
        self.assertIn("'broken' == 'fixed'", result["failures"][0])
        self.assertEqual(result["failures"][1:], [
            "panel default: seed 4: its replay differs", "panel other: seed 4: its replay differs"])
        self.assertNotIn("not_completed", result)

    def test_a_static_failure_stops_the_tests_and_the_panel(self):
        # The slow test beats in a process of its own, as the tests of the CLI do.
        self.commit({
            "foursouls/beat.py": BEAT,
            "foursouls/diagnostics.py": "from foursouls.beat import beat\nbeat('panel')\n",
            "tests/test_slow.py": "import subprocess, sys\nfrom foursouls import beat\n"
            "def test_slow():\n    subprocess.run([sys.executable, beat.__file__, 'test'])\n",
            "static-fails": "a type error\nWould reformat: game.py",
        })
        # Fewer places than processes: some never start.
        done, result = self.verify("--jobs", "8", "--profile", "default", "--profile", "other")
        beats = {file: file.stat().st_size for file in (self.root.parent / "beats").iterdir()}
        self.assertEqual({file.name.split("-")[0] for file in beats}, {"test", "panel"})
        time.sleep(1)
        self.assertEqual({file: file.stat().st_size for file in beats}, beats)
        self.assertEqual(set((self.root.parent / "beats").iterdir()), set(beats))
        self.assertEqual((done.returncode, result["ok"]), (1, False), done.stderr)
        self.assertEqual(result["failures"], [
            "scripts/quality.py: a type error\nWould reformat: game.py",
            "tests and panel not completed: stopped after that failure"])
        self.assertEqual(result["not_completed"], ["tests", "panel default", "panel other"])
        self.assertEqual((result["panel"], "tests" in result), ({}, False))

    def test_the_next_run_after_an_early_stop_is_complete(self):
        self.commit({"static-fails": "a type error"})
        self.assertEqual(self.verify()[1]["failures"][0], "scripts/quality.py: a type error")
        (self.root / "static-fails").unlink()
        self.commit({})
        done, result = self.verify()
        self.assertEqual((done.returncode, result["tests"]["passed"]), (0, 3), done.stdout)
        self.assertEqual(result["panel"]["default"]["commands"], 2190)
        self.assertNotIn("not_completed", result)

    def test_a_failed_ratchet_is_reported(self):
        self.commit({"ratchet-fails": ""})
        done, result = self.verify()
        self.assertEqual((done.returncode, result["failures"]), (1, ["scripts/quality.py: coverage fell"]))
        # The tests had already run, so the panel is reported too.
        self.assertEqual(result["panel"]["default"]["commands"], 2190)

    def test_a_new_pytest_call_is_not_replaced_silently(self):
        self.commit({"scripts/quality.py": QUALITY.replace('"--cov", ', '"--cov", "-x", ')})
        done, result = self.verify()
        self.assertEqual(done.returncode, 1)
        self.assertIn("calls pytest in a new way", result["failures"][0])

    def test_only_a_clean_commit_on_its_base_is_accepted(self):
        (self.root / "extra.py").write_text("")
        done, _ = self.verify()
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("commit the candidate first", done.stderr)
        (self.root / "extra.py").unlink()
        other = self.commit({"notes.md": "x"})
        self.git("checkout", "-q", self.base)
        self.base = other
        self.assertIn("not an ancestor", self.verify()[0].stderr)


if __name__ == "__main__":
    unittest.main()
