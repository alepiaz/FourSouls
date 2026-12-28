"""Verify one committed Four Souls candidate, with its slow checks in parallel.

    uv venv --python 3.12 ENV
    uv pip install --python ENV -e "WORKTREE[dev,quality]"
    ENV/python verify.py WORKTREE BASE OUT [--profile NAME ...] [--jobs N]

It runs the repository's own scripts/quality.py, with its single pytest call split
into parts, and the fixed diagnostics panel on the base and on the candidate, one
process for each seed. Nothing is skipped: the parts must add up to the number of
tests that pytest collects, and quality.py keeps every other check and its ratchet.

Everything starts together. When quality.py fails before its pytest call, as it does
for a static check, the tests and the panel are stopped and reported as not completed.
A failed test or a changed panel stops nothing, and the report is complete.

OUT is a private directory outside the worktree. It receives verification.json,
which names the exact head and base, and the log of every process. The exit code is
0 only when everything passed and the panel equals the base for every seed. For a
candidate that changes the panel on purpose, pass --expect-panel-change: the changed
seeds are still listed, and the PR must explain them. The same PR must also update
the expected values of the fixed panel, as CI requires.
"""

import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import perf_counter

SEEDS = range(20)
PARTS = 16  # more parts than processes, so a slow file does not hold back the rest
DEFAULT = "default"  # the profile that the diagnostics command uses by itself
PYTEST_CALL = ("pytest", "--cov", "--cov-report=json:reports/quality/coverage.json")
# What CI expects from the full fixed panel, and the fields that it compares.
EXPECTED_PANEL = "foursouls/data/fixed_panel.json"
EXPECTED_FIELDS = ("seed", "commands", "winner", "trace_sha256", "final_sha256")
COUNTED = re.compile(r"(\d+) (passed|failed|skipped|xfailed|xpassed|errors?)\b")


class Failure(Exception):
    """A check that did not pass, with the evidence to show."""


class EarlyFailure(Failure):
    """quality.py failed before it asked for the tests."""


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if result.returncode:
        raise Failure(f"git {args[0]}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def python(args, log, *, cwd, env=None, launch=subprocess.Popen):
    """Run one Python process and return its exit code and output."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("wb") as stream:
        code = launch(
            [sys.executable, *map(str, args)],
            cwd=cwd,
            env={**os.environ, **(env or {})},
            stdout=stream,
            stderr=subprocess.STDOUT,
        ).wait()
    return code, log.read_text(encoding="utf-8", errors="replace")


class Background(ThreadPoolExecutor):
    """The tests and the panel, which run beside quality.py and can be stopped."""

    def __init__(self, jobs):
        super().__init__(jobs)
        self.lock, self.processes, self.stopped = Lock(), [], False

    def __exit__(self, kind, *rest):
        if kind:
            self.stop()
        return super().__exit__(kind, *rest)

    def submit(self, function, *args, **options):
        return super().submit(function, *args, launch=self.launch, **options)

    def launch(self, *args, **options):
        # With the lock, stop() cannot miss a process that is just starting.
        with self.lock:
            if self.stopped:
                raise Failure("stopped before it started")
            # On POSIX the new session is a group that holds its children too.
            process = subprocess.Popen(*args, start_new_session=True, **options)
            self.processes.append(process)
        return process

    def stop(self):
        """End every process, with those that it started, and wait for them."""
        with self.lock:
            self.stopped = True
        self.shutdown(wait=False, cancel_futures=True)
        alive = [process for process in self.processes if process.poll() is None]
        if os.name == "nt":
            # In a virtual environment python.exe starts the real interpreter, so
            # ending that one process is not enough.
            ids = [word for process in alive for word in ("/PID", str(process.pid))]
            if ids:
                subprocess.run(["taskkill", "/T", "/F", *ids], capture_output=True)
        else:
            for process in alive:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
        for process in alive:
            process.kill()  # does nothing when the process has already ended
            process.wait()


def identify(root, base, out):
    if sys.version_info[:2] != (3, 12):
        raise Failure(f"needs Python 3.12, not {sys.version.split()[0]}")
    if out.is_relative_to(root):
        raise Failure("OUT must be outside the worktree")
    if git(root, "status", "--porcelain").strip():
        raise Failure("the worktree has local changes: commit the candidate first")
    head = git(root, "rev-parse", "HEAD").decode().strip()
    base = git(root, "rev-parse", f"{base}^{{commit}}").decode().strip()
    if git(root, "merge-base", head, base).decode().strip() != base:
        raise Failure("the base is not an ancestor of the candidate")
    return head, base


# ── Tests ───────────────────────────────────────────────────────────────────


def split(files, parts):
    """Share the test files out by size, so the parts take a similar time."""
    shares = [[] for _ in range(min(parts, len(files)))]
    sizes = [0] * len(shares)
    for file in sorted(files, key=lambda path: (-path.stat().st_size, str(path))):
        smallest = sizes.index(min(sizes))
        shares[smallest].append(file)
        sizes[smallest] += file.stat().st_size
    return shares


def start_tests(pool, root, out):
    files = [path.relative_to(root) for path in (root / "tests").rglob("test_*.py")]
    shares = split([root / file for file in files], PARTS)
    collected = pool.submit(
        python, ["-m", "pytest", "--collect-only", "-p", "no:cacheprovider"],
        out / "collect.log", cwd=root,
    )
    parts = [
        pool.submit(
            python,
            ["-m", "pytest", "--cov", "--cov-report=", "-p", "no:cacheprovider",
             f"--basetemp={out / f'tmp-{index}'}", *share],
            out / f"pytest-{index}.log",
            cwd=root,
            env={"COVERAGE_FILE": str(out / f".coverage.{index}")},
        )
        for index, share in enumerate(shares)
    ]
    return collected, parts


def finish_tests(collected, parts):
    """Add up the parts, which must cover every collected test."""
    code, text = collected.result()
    found = re.search(r"(\d+) tests? collected", text)
    if code or not found:
        raise Failure("pytest could not collect the tests:\n" + text[-3000:])
    counts, broken = Counter(), []
    for part in parts:
        code, text = part.result()
        last = (text.strip().splitlines() or [""])[-1]
        for number, kind in COUNTED.findall(last):
            counts[kind.removesuffix("s") if kind == "errors" else kind] += int(number)
        if code:
            broken.append(text[-3000:])
    tests = {"collected": int(found[1]), **counts}
    if broken:
        raise Failure("pytest failed:\n" + "\n".join(broken))
    if counts.total() != tests["collected"]:
        raise Failure(f"the parts ran {counts.total()} of {tests['collected']} tests")
    return tests


def join_coverage(root, out, parts):
    env = {"COVERAGE_FILE": str(out / ".coverage")}
    shards = [out / f".coverage.{index}" for index in range(parts)]
    target = PYTEST_CALL[-1].split(":", 1)[1]
    for name, args in (
        ("combine", ["combine", *shards]), ("json", ["json", "-q", "-o", target]),
    ):
        code, text = python(["-m", "coverage", *args], out / f"cov-{name}.log", cwd=root, env=env)
        if code:
            raise Failure("coverage failed:\n" + text[-3000:])


def quality(root, out, collected, parts):
    """Run scripts/quality.py unchanged, except that its pytest call uses the parts."""
    spec = importlib.util.spec_from_file_location("quality", root / "scripts/quality.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    original, tests, kind = module.run, {}, EarlyFailure

    def run(name, *args, **options):
        nonlocal kind
        if name != "pytest":
            return original(name, *args, **options)
        if (name, *args) != PYTEST_CALL:
            raise kind("scripts/quality.py calls pytest in a new way: update verify.py")
        kind = Failure
        tests.update(finish_tests(collected, parts))
        join_coverage(root, out, len(parts))
        return f"{tests['passed']} passed in {len(parts)} parts"

    module.run = run
    printed, arguments = io.StringIO(), sys.argv
    sys.argv = ["quality.py"]
    try:
        # quality.py expects to start from the root of the repository.
        with contextlib.chdir(root), contextlib.redirect_stdout(printed):
            module.main()
    except Failure:
        raise
    except SystemExit as stop:
        if stop.code:
            raise kind(f"scripts/quality.py: {stop.code}") from None
    except Exception as error:
        raise kind(f"scripts/quality.py stopped: {error!r}") from error
    finally:
        sys.argv = arguments
        (out / "quality.log").write_text(printed.getvalue(), encoding="utf-8")
    if not tests:
        raise kind("scripts/quality.py did not run pytest: update verify.py")
    ratchet = json.loads((root / "reports/quality/ratchet.json").read_text(encoding="utf-8"))
    return tests, ratchet["coverage"]


# ── Panel ───────────────────────────────────────────────────────────────────


def export(root, revision, target):
    """Write the files of one commit, without touching the worktree."""
    shutil.rmtree(target, ignore_errors=True)
    with tarfile.open(fileobj=io.BytesIO(git(root, "archive", revision))) as archive:
        archive.extractall(target, filter="data")


def start_panel(pool, tree, out, profile):
    """Play every seed in its own process, through the public command."""
    chosen = [] if profile == DEFAULT else ["--profile", profile]
    return [
        pool.submit(
            python,
            ["-m", "foursouls.diagnostics", "--seed", seed, *chosen, "--output", out / str(seed)],
            out / f"{seed}.log",
            cwd=tree,
        )
        for seed in SEEDS
    ]


def finish_panel(jobs, out):
    rows, problems = [], []
    for seed, job in zip(SEEDS, jobs, strict=True):
        code, text = job.result()
        report = out / str(seed) / "report.json"
        if not report.exists():
            raise Failure(f"seed {seed} gave no report:\n{text[-3000:]}")
        report = json.loads(report.read_text(encoding="utf-8"))
        rows += report["results"]
        if code:
            reason = "its replay differs" if report["divergences"] else "error or unexplained cap"
            problems.append(f"seed {seed}: {reason}")
    return {"rows": rows, "problems": problems}


def unexpected(root, rows):
    """Compare the candidate with the expected panel that it commits.

    The diagnostics command does this only when one process plays every seed, which
    never happens here: without this check, CI would be the first to fail.
    """
    path = root / EXPECTED_PANEL
    if not path.exists():
        return [f"{EXPECTED_PANEL} is missing"]
    expected = {row["seed"]: row for row in json.loads(path.read_text(encoding="utf-8"))}
    seeds = [
        row["seed"] for row in rows
        if expected.get(row["seed"]) != {key: row[key] for key in EXPECTED_FIELDS}
    ]
    return [f"seeds {seeds} differ from {EXPECTED_PANEL}, so CI will fail"] if seeds else []


def describe(rows):
    """Totals and one digest, in the form that earlier deliveries recorded."""
    keys = ("seed", "commands", "trace_sha256", "final_sha256")
    text = json.dumps([[row[key] for key in keys] for row in rows], separators=(",", ":"))
    return {
        "commands": sum(row["commands"] for row in rows),
        "outcomes": dict(Counter(row["outcome"] for row in rows)),
        "winners": dict(Counter(row["winner"] for row in rows if row["winner"])),
        "digest": sha256(text.encode()).hexdigest(),
    }


def compare(before, after):
    changed = [
        new["seed"] for old, new in zip(before["rows"], after["rows"], strict=True) if old != new
    ]
    return {
        **describe(after["rows"]),
        "base_digest": describe(before["rows"])["digest"],
        "changed_seeds": changed,
        "problems": after["problems"],
    }


# ── Command ─────────────────────────────────────────────────────────────────


def verify(root, base, out, profiles, jobs, expect_change):
    head, base = identify(root, base, out)
    shutil.rmtree(out / head, ignore_errors=True)
    logs = out / head
    logs.mkdir(parents=True)
    result = {"head": head, "base": base, "python": sys.version.split()[0]}
    failures = []
    with Background(jobs) as pool:
        # The longest jobs start first. The checks of quality.py run beside them.
        collected, parts = start_tests(pool, root, logs)
        export(root, base, logs / "base")
        panels = {}
        for profile in profiles:
            # The base result depends only on its commit, so a later run reuses it.
            saved = out / f"panel-{base}-{profile}.json"
            before = None if saved.exists() else start_panel(
                pool, logs / "base", logs / f"base-{profile}", profile)
            panels[profile] = saved, before, start_panel(
                pool, root, logs / f"head-{profile}", profile)
        try:
            result["tests"], result["coverage"] = quality(root, logs, collected, parts)
        except EarlyFailure as failure:
            pool.stop()
            result["not_completed"] = ["tests", *(f"panel {profile}" for profile in panels)]
            failures += [str(failure), "tests and panel not completed: stopped after that failure"]
            panels = {}
        except Failure as failure:
            failures.append(str(failure))
        result["panel"] = {}
        for profile, (saved, before, after) in panels.items():
            try:
                if before is not None:
                    rows = finish_panel(before, logs / f"base-{profile}")
                    saved.write_text(json.dumps(rows), encoding="utf-8")
                now = finish_panel(after, logs / f"head-{profile}")
                if profile == DEFAULT:
                    now["problems"] += unexpected(root, now["rows"])
                panel = compare(json.loads(saved.read_text(encoding="utf-8")), now)
            except Failure as failure:
                failures.append(f"panel {profile}: {failure}")
                continue
            result["panel"][profile] = panel
            failures += [f"panel {profile}: {problem}" for problem in panel["problems"]]
            if panel["changed_seeds"] and not expect_change:
                failures.append(f"panel {profile} differs from the base: seeds {panel['changed_seeds']}")
    if git(root, "status", "--porcelain").strip() or identify(root, base, out)[0] != head:
        failures.append("the worktree changed during the run")
    return {**result, "failures": failures, "ok": not failures}


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("worktree", type=Path)
    parser.add_argument("base", help="base commit of the candidate")
    parser.add_argument("out", type=Path, help="private directory outside the worktree")
    parser.add_argument("--profile", action="append", help="panel profile; repeat for more")
    parser.add_argument("--jobs", type=int, default=min(10, max(2, (os.cpu_count() or 4) - 2)))
    parser.add_argument("--expect-panel-change", action="store_true")
    args = parser.parse_args()
    out, started = args.out.resolve(), perf_counter()
    try:
        result = verify(
            args.worktree.resolve(), args.base, out, args.profile or [DEFAULT], args.jobs,
            args.expect_panel_change,
        )
    except Failure as failure:
        parser.exit(2, f"{failure}\n")
    result["seconds"] = round(perf_counter() - started)
    text = json.dumps(result, indent=2) + "\n"
    (out / result["head"] / "verification.json").write_text(text, encoding="utf-8")
    print(text, end="")
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
