"""The mutation review must find its targets and must not overstate a detection."""

import runpy
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "mutation_review.py"
REVIEW = runpy.run_path(str(SCRIPT))

FAILED = "<testcase classname='tests.a' name='test_b'><failure/></testcase>"
BROKEN = "<testcase classname='tests.a' name='test_c'><error/></testcase>"


def test_every_mutation_target_matches_its_source_once():
    # If this fails, move the target to the code that now has the behavior, and
    # keep the defect that the mutation was written to simulate.
    assert REVIEW["broken_targets"]() == {}


@pytest.mark.parametrize("name", REVIEW["MUTATIONS"])
def test_every_mutation_changes_its_file(tmp_path, name):
    filename, _, mutated = REVIEW["MUTATIONS"][name]
    copy = tmp_path / filename
    copy.parent.mkdir(parents=True)
    source = (REVIEW["ROOT"] / filename).read_text(encoding="utf-8")
    copy.write_text(source, encoding="utf-8")

    REVIEW["mutate"](tmp_path, name)

    changed = copy.read_text(encoding="utf-8")
    assert changed != source
    assert mutated in changed


@pytest.mark.parametrize(
    ("code", "cases", "outcome"),
    [
        pytest.param(0, "", ("survived", None), id="tests-pass"),
        pytest.param(1, BROKEN + FAILED, ("killed", "tests.a::test_b"), id="failure"),
        pytest.param(1, BROKEN, ("error (no failed test)", None), id="fixture-error"),
        pytest.param(2, FAILED, ("error (exit 2)", None), id="collection-error"),
        pytest.param(1, None, ("error (exit 1)", None), id="no-report"),
    ],
)
def test_only_a_failed_test_counts_as_a_detection(tmp_path, code, cases, outcome):
    junit = tmp_path / "junit.xml"
    if cases is not None:
        junit.write_text(f"<testsuite>{cases}</testsuite>", encoding="utf-8")

    assert REVIEW["classify"](code, junit) == outcome


def test_a_timeout_is_not_a_detection(tmp_path, monkeypatch):
    def hang(command, **_):
        raise subprocess.TimeoutExpired(command, REVIEW["TIMEOUT_SECONDS"])

    run_scenario = REVIEW["run_scenario"]
    monkeypatch.setattr(subprocess, "run", hang)
    monkeypatch.setitem(run_scenario.__globals__, "REPORT", tmp_path)

    assert run_scenario(tmp_path, "clean") == ("timeout (90 s)", None)
