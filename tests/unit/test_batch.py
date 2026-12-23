"""Batches give the same files for the same games, however they are split."""

import json
import platform
import weakref
from dataclasses import replace

import pytest

from agents.combat_bot import choose_command
from agents.registry import POLICIES
from foursouls import batch
from foursouls.batch import BatchConfig, derive_seed, main, merge, play, run_batch
from foursouls.cards.loot import LOOT_COIN
from foursouls.diagnostics import Run, first_divergence, run_seed
from foursouls.engine.observation import Observation
from foursouls.model.commands import AttackMonster
from foursouls.profiles import MIXED_EDITION_DEMO, PROFILES
from foursouls.scenario import replay

MIXED = BatchConfig(master_seed=7, policies=("combat", "economy"), cap=40)


@pytest.fixture(autouse=True)
def known_revision(monkeypatch):
    monkeypatch.setenv("GITHUB_SHA", "a-revision")


def _files(directory):
    return [(directory / name).read_bytes() for name in (batch.GAMES, batch.MANIFEST)]


def _rows(directory):
    lines = (directory / batch.GAMES).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def _shard(tmp_path, start, games, config=MIXED):
    path = tmp_path / f"shard-{start}"
    run_batch(config, games, path, start=start)
    return path


# ── Reproducible games ──────────────────────────────────────────────────────


def test_same_batch_twice_gives_identical_files(tmp_path):
    first = run_batch(MIXED, 3, tmp_path / "first")
    assert run_batch(MIXED, 3, tmp_path / "second") == first
    assert _files(tmp_path / "first") == _files(tmp_path / "second")
    assert len({row["trace_sha256"] for row in _rows(tmp_path / "first")}) == 3


def test_one_batch_equals_its_shards_joined_in_order(tmp_path):
    # Game 10 is won on turn 18, in 585 commands. Its neighbours reach this cap.
    config = BatchConfig(master_seed=0, policies=("combat", "combat"), cap=600)
    whole = run_batch(config, 3, tmp_path / "whole", start=9)
    late = _shard(tmp_path, 10, 2, config)  # execution order must not matter
    early = _shard(tmp_path, 9, 1, config)
    assert merge([early, late], tmp_path / "joined") == whole
    assert _files(tmp_path / "joined") == _files(tmp_path / "whole")
    assert (whole["totals"]["wins"], whole["totals"]["caps"]) == (1, 2)
    assert whole["totals"]["wins_by_seat"] == {"P1": 0, "P2": 1}
    won = _rows(tmp_path / "whole")[1]
    assert (won["index"], won["turns"], won["commands"]) == (10, 18, 585)


def test_seed_depends_on_master_seed_index_and_stream():
    # Pinned: another value silently changes every batch recorded before it.
    assert derive_seed(0, 0, "referee") == 593768507107215268
    seeds = {
        derive_seed(master, index, stream)
        for master in (0, 1, 11)
        for index in (0, 1, 11)
        for stream in ("referee", "policy-0", "policy-1")
    }
    assert len(seeds) == 27


def test_combat_policy_on_every_seat_is_the_fixed_panel_game():
    explicit = run_seed(3, 300, policies={"P1": choose_command, "P2": choose_command})
    assert first_divergence(run_seed(3, 300), explicit) is None


# ── Policies ────────────────────────────────────────────────────────────────


def test_each_seat_uses_its_own_policy_and_sees_only_its_own_view(monkeypatch):
    seen = {"P1": set(), "P2": set()}
    seats = iter(seen)

    def spy(_rng):
        seat = next(seats)

        def choose(view):
            assert type(view) is Observation
            seen[seat].add(view.viewer)
            return choose_command(view)

        return choose

    monkeypatch.setitem(POLICIES, "spy", spy)
    run = play(replace(MIXED, policies=("spy", "spy")), 0)
    assert run.summary["error"] is None
    assert seen == {"P1": {"P1"}, "P2": {"P2"}}


@pytest.mark.parametrize(
    ("policies", "buyer"),
    [(("combat", "economy"), "P2"), (("economy", "combat"), "P1")],
)
def test_policies_follow_seat_order(policies, buyer):
    run = play(BatchConfig(master_seed=0, policies=policies, cap=400), 0)
    played = {
        row["actor"] for row in run.trace[1:] if row["command"]["kind"] == "PLAY_LOOT"
    }
    assert played == {buyer}


def test_policy_rng_is_private_reproducible_and_apart_from_the_referee(monkeypatch):
    draws = []

    def drawing(rng):
        def choose(view):
            draws.append(rng.randint(1, 10**9))
            return choose_command(view)

        return choose

    monkeypatch.setitem(POLICIES, "drawing", drawing)
    plain = play(replace(MIXED, policies=("combat", "combat")), 0)
    noisy = play(replace(MIXED, policies=("drawing", "drawing")), 0)
    assert first_divergence(plain, noisy) is None  # the referee's dice did not move
    first = draws.copy()
    draws.clear()
    play(replace(MIXED, policies=("drawing", "drawing")), 0)
    assert draws == first
    assert len(set(first)) == len(first) == 40


# ── Totals and evidence ─────────────────────────────────────────────────────


def _script_outcomes(monkeypatch, *outcomes):
    results = iter(outcomes)

    def scripted(*args, **options):
        run = run_seed(*args, **options)
        outcome, winner = next(results)
        return Run({**run.summary, "outcome": outcome, "winner": winner}, run.trace)

    monkeypatch.setattr(batch, "run_seed", scripted)


def test_every_attempt_has_exactly_one_outcome(tmp_path, monkeypatch):
    _script_outcomes(
        monkeypatch,
        ("win", "P2"),
        ("tie", None),
        ("cap", None),
        ("error", "P1"),  # won, but its final summary failed
        ("win", "P2"),
    )
    totals = run_batch(MIXED, 5, tmp_path)["totals"]
    rows = _rows(tmp_path)
    assert totals["attempts"] == 5
    assert [totals[key] for key in ("wins", "ties", "caps", "errors")] == [2, 1, 1, 1]
    assert totals["wins_by_seat"] == {"P1": 0, "P2": 2}
    assert totals["commands"] == sum(row["commands"] for row in rows) == 200
    assert totals["commands"] == sum(totals["command_counts"].values())


def test_unknown_outcome_leaves_the_batch_unfinished(tmp_path, monkeypatch):
    _script_outcomes(monkeypatch, ("win", "P1"), ("stalled", None))
    with pytest.raises(ValueError, match="do not add up to 2 games"):
        run_batch(MIXED, 2, tmp_path)
    assert not (tmp_path / batch.MANIFEST).exists()


def test_batch_records_its_configuration(tmp_path, monkeypatch):
    config = run_batch(MIXED, 1, tmp_path)["config"]
    assert config["revision"] == "a-revision"
    assert config["python"] == platform.python_version()
    assert config["seed_derivation"] == "sha256-v1"
    assert config["conservation"] is True
    assert config["policies"] == {"P1": "combat", "P2": "economy"}
    assert (config["master_seed"], config["cap"]) == (7, 40)
    assert config["profile"]["profile_id"] == "mixed-edition-demo"
    three_cents = replace(MIXED, profile_id="mixed-edition-demo-3c").describe()
    assert three_cents["profile"] != config["profile"]
    assert three_cents["deck_sha256"] == config["deck_sha256"]
    coins = replace(MIXED_EDITION_DEMO, profile_id="coins", loot=((LOOT_COIN, 40),))
    monkeypatch.setitem(PROFILES, "coins", coins)
    other_deck = replace(MIXED, profile_id="coins").describe()
    assert other_deck["deck_sha256"] != config["deck_sha256"]


def test_selected_trace_replays_without_its_policies(tmp_path):
    traced = run_batch(MIXED, 2, tmp_path / "traced", start=4, traces=[5])
    scenario = json.loads((tmp_path / "traced/game-5.json").read_text("utf-8"))
    assert replay(scenario) is None
    assert scenario["final_state"] == _rows(tmp_path / "traced")[1]["final_sha256"]
    assert not (tmp_path / "traced/game-4.json").exists()
    assert run_batch(MIXED, 2, tmp_path / "plain", start=4) == traced


# ── Summary mode and measurements ───────────────────────────────────────────


def test_batch_keeps_only_the_chosen_trace_and_one_game_at_a_time(
    tmp_path, monkeypatch
):
    kept, runs = [], []

    def watched(*args, **options):
        assert [run() for run in runs] == [None] * len(runs)  # earlier runs are gone
        run = run_seed(*args, **options)
        kept.append(len(run.trace))
        runs.append(weakref.ref(run))
        return run

    monkeypatch.setattr(batch, "run_seed", watched)
    run_batch(MIXED, 4, tmp_path, traces=[2])
    assert kept == [0, 0, MIXED.cap + 1, 0]


def test_measurement_is_written_beside_an_unchanged_batch(tmp_path, monkeypatch):
    options = ["--games", 2, "--start", 3, "--cap", 30, "--trace", 4, "--trace", 4]
    assert _main(monkeypatch, "run", tmp_path / "plain", *options) == 0
    assert not (tmp_path / "plain" / batch.PERFORMANCE).exists()
    clock = iter([10.0, 14.0])
    monkeypatch.setattr(batch, "perf_counter", lambda: next(clock))
    assert _main(monkeypatch, "run", tmp_path / "timed", *options, "--measure") == 0
    assert _files(tmp_path / "timed") == _files(tmp_path / "plain")
    record = json.loads((tmp_path / "timed" / batch.PERFORMANCE).read_text("utf-8"))
    assert (record["start"], record["games"], record["commands"]) == (3, 2, 60)
    assert record["seconds"] == 4
    assert (record["games_per_second"], record["commands_per_second"]) == (0.5, 15)
    assert record["config"]["python"] == platform.python_version()
    assert record["machine"]["system"] == platform.platform()
    assert record["log"]["full_traces"] == [4]
    # A Python process needs more than 8 MiB, and this suite far less than 8 GiB.
    assert 2**23 < record["peak_memory_bytes"] < 2**33


# ── Refusals ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"policies": ("combat",)}, "one policy for each"),
        ({"policies": ("combat", "clever")}, "unknown policies"),
        ({"profile_id": "missing"}, "unknown game profile"),
        ({"cap": 0}, "cap must be between"),
        ({"cap": 4001}, "cap must be between"),
    ],
)
def test_invalid_configuration_is_refused(change, message):
    with pytest.raises(ValueError, match=message):
        replace(MIXED, **change)


@pytest.mark.parametrize(
    ("games", "options", "message"),
    [
        (0, {}, "at least one game"),
        (1, {"start": -1}, "start from 0"),
        (2, {"start": 3, "traces": [2, 3]}, r"not in this batch: \[2\]"),
    ],
)
def test_invalid_range_is_refused_before_writing(tmp_path, games, options, message):
    with pytest.raises(ValueError, match=message):
        run_batch(MIXED, games, tmp_path / "out", **options)
    assert not (tmp_path / "out").exists()


def test_finished_batch_is_never_overwritten(tmp_path):
    run_batch(MIXED, 1, tmp_path)
    before = _files(tmp_path)
    with pytest.raises(FileExistsError):
        run_batch(MIXED, 2, tmp_path)
    assert _files(tmp_path) == before


@pytest.mark.parametrize("starts", [(2, 0), (0, 3), (0, 0)])
def test_merge_refuses_disorder_gaps_and_overlaps(tmp_path, starts):
    paths = {start: _shard(tmp_path, start, 2) for start in set(starts)}
    with pytest.raises(ValueError, match="expected"):
        merge([paths[start] for start in starts], tmp_path / "joined")
    assert not (tmp_path / "joined").exists()


def test_merge_refuses_another_configuration(tmp_path):
    first = _shard(tmp_path, 0, 1)
    other = _shard(tmp_path, 1, 1, replace(MIXED, policies=("economy", "combat")))
    with pytest.raises(ValueError, match="different configuration"):
        merge([first, other], tmp_path / "joined")


def test_merge_refuses_shards_of_unknown_code(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_SHA", "unavailable")
    shards = [_shard(tmp_path, 0, 1), _shard(tmp_path, 1, 1)]
    with pytest.raises(ValueError, match="unknown revision"):
        merge(shards, tmp_path / "joined")


def _edit_manifest(shard, **changes):
    path = shard / batch.MANIFEST
    manifest = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**manifest, **changes}), encoding="utf-8")


def test_merge_refuses_damaged_shards(tmp_path):
    good, bad = _shard(tmp_path, 0, 1), _shard(tmp_path, 1, 2)
    games = bad / batch.GAMES
    original = games.read_bytes()
    games.write_bytes(original.splitlines(keepends=True)[0])
    with pytest.raises(ValueError, match="do not match their recorded digest"):
        merge([good, bad], tmp_path / "truncated")
    games.write_bytes(original)
    _edit_manifest(bad, games=3)
    with pytest.raises(ValueError, match="do not add up to 4 games"):
        merge([good, bad], tmp_path / "miscounted")
    _edit_manifest(bad, games=2, start=0)  # its lines are still games 1 and 2
    with pytest.raises(ValueError, match="expected game 0, got 1"):
        merge([bad], tmp_path / "relabelled")
    _edit_manifest(bad, config={"version": 0})
    with pytest.raises(ValueError, match="unsupported batch version"):
        merge([bad], tmp_path / "version")
    (bad / batch.MANIFEST).unlink()
    with pytest.raises(FileNotFoundError):
        merge([good, bad], tmp_path / "unfinished")


# ── Command line ────────────────────────────────────────────────────────────


def _main(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["batch", *map(str, args)])
    return main()


def test_cli_runs_and_merges_shards(tmp_path, monkeypatch, capsys):
    shards = [tmp_path / "a", tmp_path / "b"]
    chosen = ["--master-seed", 7, "--profile", "mixed-edition-demo-3c", "--cap", 20]
    for start, shard in enumerate(shards):
        options = ["--games", 1, "--start", start, "--trace", start]
        assert _main(monkeypatch, "run", shard, *chosen, *options) == 0
        assert (shard / f"game-{start}.json").exists()
    capsys.readouterr()
    assert _main(monkeypatch, "merge", tmp_path / "joined", *shards) == 0
    printed = json.loads(capsys.readouterr().out)
    assert (printed["totals"]["attempts"], printed["totals"]["caps"]) == (2, 2)
    manifest = json.loads((tmp_path / "joined" / batch.MANIFEST).read_text("utf-8"))
    expected = BatchConfig(7, ("combat", "combat"), "mixed-edition-demo-3c", 20)
    assert manifest["config"] == expected.describe()
    with pytest.raises(SystemExit, match="2"):
        _main(monkeypatch, "merge", tmp_path / "again", *reversed(shards))


def test_cli_fails_when_a_game_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(POLICIES, "broken", lambda _rng: lambda _view: AttackMonster(9))
    options = ["--games", 1, "--cap", 20, "--policies", "combat", "broken"]
    assert _main(monkeypatch, "run", tmp_path, *options) == 1
    assert json.loads(capsys.readouterr().out)["totals"]["errors"] == 1
    assert "illegal command" in _rows(tmp_path)[0]["error"]["message"]
