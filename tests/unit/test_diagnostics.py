"""The diagnostic contract, independently of the full CI panel."""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from foursouls import diagnostics
from foursouls.cards.loot import LOOT_COIN
from foursouls.engine.events import CardDiscarded, GameWon
from foursouls.engine.game_loop import Game, StepResult
from foursouls.engine.rng import RNG
from foursouls.model.commands import AttackMonster, PassPriority
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.profiles import PROFILES
from foursouls.rulesets.common import effects, shop
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import complete_turn, reach_action


def test_short_panel_replays_and_records_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_SHA", "ci-revision")
    report = diagnostics.run_panel([0], 2, output=tmp_path)
    assert report["totals"] == {
        "wins": 0,
        "ties": 0,
        "caps": 1,
        "errors": 0,
        "commands": 2,
    }
    assert report["profile"]["revision"] == "ci-revision"
    assert report["divergences"] == []
    assert report["panel_changes"] is None
    assert (tmp_path / "report.json").exists()
    assert (tmp_path / "seed-0.json").exists()


def test_panel_records_simultaneous_winners_as_a_tie(tmp_path, monkeypatch):
    step = Game.step

    def terminal_step(game, command, *, actor=None):
        result = step(game, command, actor=actor)
        game.game_over = True
        wins = tuple(
            GameWon(player_id=seat, soul_count=4) for seat in game.state.turn_order
        )
        return StepResult(events=result.events + wins)

    monkeypatch.setattr(Game, "step", terminal_step)
    report = diagnostics.run_panel([0], 2, output=tmp_path)
    row = report["results"][0]
    assert row["outcome"] == "tie"
    assert row["tied_players"] == ["P1", "P2"]
    assert row["winner"] is None
    assert report["totals"]["ties"] == 1
    assert not report["divergences"]


def test_panel_records_local_git_revision(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_SHA", raising=False)

    def git_revision(args, *, text, stderr, cwd):
        assert args == ["git", "rev-parse", "HEAD"]
        assert cwd == Path(diagnostics.__file__).parent
        assert text is True
        return "local-revision\n"

    monkeypatch.setattr(diagnostics.subprocess, "check_output", git_revision)
    report = diagnostics.run_panel([0], 2, output=tmp_path)
    assert report["profile"]["revision"] == "local-revision"


def test_panel_records_unavailable_revision_without_git(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_SHA", raising=False)

    def missing_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(diagnostics.subprocess, "check_output", missing_git)
    report = diagnostics.run_panel([0], 2, output=tmp_path)
    assert report["profile"]["revision"] == "unavailable"


def _panel_command(monkeypatch, output, *options, panel):
    """Run the command and return its exit code and its report."""
    chosen = ["--panel", panel] if panel != "fixed" else []
    monkeypatch.setattr(
        "sys.argv", ["tool", "--output", str(output), *chosen, *options]
    )
    code = diagnostics.main()
    return code, json.loads((output / "report.json").read_text(encoding="utf-8"))


def _shrink(panel, seeds, cap, path, monkeypatch):
    """Shrink a panel to a few short games, with their right values in ``path``."""
    small = replace(diagnostics.PANELS[panel], seeds=seeds, cap=cap, expected=path)
    monkeypatch.setitem(diagnostics.PANELS, panel, small)
    games = [
        diagnostics.run_seed(
            seed, cap, small.profile_id, small.policies(("P1", "P2"), seed)
        ).summary
        for seed in seeds
    ]
    rows = [{key: game[key] for key in small.fields} for game in games]
    path.write_text(json.dumps(rows), encoding="utf-8")


@pytest.fixture(params=["fixed", "scoring"])
def panel(request):
    return request.param


@pytest.fixture
def expected_panel(panel, tmp_path, monkeypatch):
    path = tmp_path / "expected.json"
    _shrink(panel, (0, 1, 2), 2, path, monkeypatch)
    return path


def test_panel_with_the_expected_games_passes(
    panel, expected_panel, tmp_path, monkeypatch, capsys
):
    code, report = _panel_command(monkeypatch, tmp_path / "report", panel=panel)
    assert (code, report["panel_changes"]) == (0, [])
    assert report["totals"]["commands"] == 6
    assert "PANEL_CHANGED" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "field", ["commands", "winner", "trace_sha256", "final_sha256"]
)
def test_one_altered_value_fails_and_names_its_seed(
    field, panel, expected_panel, tmp_path, monkeypatch, capsys
):
    right = json.loads(expected_panel.read_text(encoding="utf-8"))
    altered = [dict(row) for row in right]
    altered[1][field] = "altered"
    expected_panel.write_text(json.dumps(altered), encoding="utf-8")
    before = expected_panel.read_bytes()

    # Even when the output directory is the one that holds the expected file.
    code, report = _panel_command(monkeypatch, expected_panel.parent, panel=panel)
    assert code == 1
    assert report["panel_changes"] == [
        {"seed": 1, "expected": altered[1], "actual": right[1]}
    ]
    assert "PANEL_CHANGED first at seed 1, 1 of 3 games" in capsys.readouterr().out
    assert expected_panel.read_bytes() == before  # the command never updates it

    # A person accepts the change by copying the values of that run.
    actual = expected_panel.with_name(diagnostics.ACTUAL_PANEL)
    expected_panel.write_bytes(actual.read_bytes())
    assert _panel_command(monkeypatch, tmp_path / "again", panel=panel)[0] == 0


def test_the_first_of_several_changed_seeds_is_named(
    panel, expected_panel, tmp_path, monkeypatch, capsys
):
    rows = json.loads(expected_panel.read_text(encoding="utf-8"))
    rows[2]["final_sha256"] = rows[1]["trace_sha256"] = "altered"
    expected_panel.write_text(json.dumps(rows), encoding="utf-8")
    code, report = _panel_command(monkeypatch, tmp_path / "report", panel=panel)
    assert (code, [game["seed"] for game in report["panel_changes"]]) == (1, [1, 2])
    assert "PANEL_CHANGED first at seed 1, 2 of 3 games" in capsys.readouterr().out


@pytest.mark.parametrize(
    "options",
    [
        ["--seed", "0", "--seed", "1"],
        ["--cap", "1"],
        ["--profile", "the other"],
    ],
)
def test_any_other_run_is_not_compared(
    options, panel, expected_panel, tmp_path, monkeypatch
):
    own = diagnostics.PANELS[panel].profile_id
    other = next(name for name in PROFILES if name != own)
    options = [other if option == "the other" else option for option in options]
    expected_panel.unlink()  # not even read
    code, report = _panel_command(
        monkeypatch, tmp_path / "report", *options, panel=panel
    )
    assert (code, report["panel_changes"]) == (0, None)
    assert not (tmp_path / "report" / diagnostics.ACTUAL_PANEL).exists()


def test_incomplete_expected_panel_stops_before_the_first_game(
    panel, expected_panel, tmp_path, monkeypatch
):
    rows = json.loads(expected_panel.read_text(encoding="utf-8"))
    expected_panel.write_text(json.dumps(rows[:2]), encoding="utf-8")
    monkeypatch.setattr(
        diagnostics, "run_seed", lambda *_, **__: pytest.fail("a game was played")
    )
    with pytest.raises(ValueError, match="one row for each panel seed"):
        _panel_command(monkeypatch, tmp_path / "report", panel=panel)


def test_committed_panel_has_the_layout_that_the_command_writes(panel, tmp_path):
    chosen = diagnostics.PANELS[panel]
    committed = chosen.expected.read_text(encoding="utf-8")
    rows = json.loads(committed)
    seeds = {"fixed": range(20), "scoring": range(1, 11)}[panel]
    assert [row["seed"] for row in rows] == list(seeds)
    assert diagnostics._panel_changes(rows, rows, tmp_path, chosen.fields) == []
    actual = tmp_path / diagnostics.ACTUAL_PANEL
    assert actual.read_text(encoding="utf-8") == committed


def test_every_game_of_the_scoring_panel_buys_uses_items_and_plays_loot():
    rows = json.loads(diagnostics.PANELS["scoring"].expected.read_text("utf-8"))
    for row in rows:
        counts = row["command_counts"]
        assert sum(counts.values()) == row["commands"]
        assert counts["BUY_SHOP"] and counts["ACTIVATE_ITEM"] and counts["PLAY_LOOT"]


def test_scoring_seats_draw_from_their_own_seeds():
    drawn = {}
    spy = replace(diagnostics.PANELS["scoring"], policy=lambda rng: rng.seed)
    for seed in spy.seeds:
        drawn[seed] = list(spy.policies(("P1", "P2"), seed).values())
    assert drawn[1] == [1000, 1001]
    used = [*spy.seeds, *(seed for pair in drawn.values() for seed in pair)]
    assert len(set(used)) == 3 * len(spy.seeds)  # none shared with the referee


def _cheaper_purchase(monkeypatch):
    price = shop.shop_cost
    monkeypatch.setattr(shop, "shop_cost", lambda *args: price(*args) - 1)


def _item_that_does_nothing(monkeypatch):
    monkeypatch.setattr(effects.TreasureActivateEffect, "apply", lambda *_: None)


def _loot_that_gives_one_cent_more(monkeypatch):
    apply = effects.GainCentsEffect.apply
    monkeypatch.setattr(
        effects.GainCentsEffect,
        "apply",
        lambda self, ctx: apply(replace(self, amount=self.amount + 1), ctx),
    )


@pytest.mark.parametrize(
    "defect",
    [_cheaper_purchase, _item_that_does_nothing, _loot_that_gives_one_cent_more],
)
def test_a_defect_in_each_action_fails_and_names_the_first_seed(
    defect, tmp_path, monkeypatch, capsys
):
    # In 50 commands seed 4 meets every defect, and seed 1 none.
    _shrink("scoring", (1, 4), 50, tmp_path / "expected.json", monkeypatch)
    assert _panel_command(monkeypatch, tmp_path / "right", panel="scoring")[0] == 0
    defect(monkeypatch)
    code, report = _panel_command(monkeypatch, tmp_path / "wrong", panel="scoring")
    assert (code, report["totals"]["errors"], report["divergences"]) == (1, 0, [])
    assert "PANEL_CHANGED first at seed 4, 1 of 2 games" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("problem", "code"),
    [
        ({}, 0),
        ({"totals": {"errors": 1}}, 1),
        ({"divergences": [{"seed": 0}]}, 1),
        ({"results": [{"cap_reason": "unexplained_no_combat_progress"}]}, 1),
        ({"panel_changes": [{"seed": 0}]}, 1),
    ],
)
def test_each_problem_alone_fails_the_command(problem, code, monkeypatch):
    clean = {
        "totals": {"errors": 0},
        "divergences": [],
        "results": [{"cap_reason": "continued_combat_at_cap_review_required"}],
        "panel_changes": [],
    }
    monkeypatch.setattr("sys.argv", ["tool"])
    monkeypatch.setattr(diagnostics, "run_panel", lambda *_, **__: clean | problem)
    assert diagnostics.main() == code


def test_diagnostic_detects_illegal_policy(monkeypatch):
    monkeypatch.setattr(diagnostics, "choose_command", lambda game: AttackMonster(99))
    result = diagnostics.run_seed(0, 2)
    assert result.summary["outcome"] == "error"
    assert result.summary["commands"] == 0
    assert "illegal command" in result.summary["error"]["message"]
    assert result.summary["error"]["attempted"]["command"]["slot_index"] == 99


@pytest.mark.parametrize("commands", [1, 199, 200, 201, 320])
def test_summary_run_equals_the_run_that_keeps_its_trace(commands):
    full = diagnostics.run_seed(3, commands)
    summary = diagnostics.run_seed(3, commands, keep_trace=False)
    assert summary.summary == full.summary
    assert summary.trace == []
    assert len(full.trace) == commands + 1  # setup, then every command
    assert full.summary["trace_sha256"] == diagnostics._digest(full.trace)
    last = [row["command"]["kind"] for row in full.trace[1:]][-200:]
    assert full.summary["cap_evidence"]["tail_commands"] == Counter(last)


def test_summary_run_of_a_won_game_equals_the_full_run():
    full = diagnostics.run_seed(10)
    assert full.summary["outcome"] == "win"
    assert diagnostics.run_seed(10, keep_trace=False).summary == full.summary
    assert full.summary["trace_sha256"] == diagnostics._digest(full.trace)


def test_run_that_fails_at_setup_has_an_empty_trace(monkeypatch):
    def broken_setup(*args, **options):
        raise RuntimeError("no game")

    monkeypatch.setattr(diagnostics, "build_game", broken_setup)
    result = diagnostics.run_seed(0, 2)
    assert (result.summary["outcome"], result.trace) == ("error", [])
    assert result.summary["trace_sha256"] == diagnostics._digest([])


@pytest.mark.parametrize("keep_trace", [True, False])
def test_command_that_cannot_be_recorded_ends_the_game_in_error(
    monkeypatch, keep_trace
):
    step = Game.step

    def unreadable_third_step(game, command, *, actor=None):
        nonlocal steps
        steps += 1
        result = step(game, command, actor=actor)
        if steps == 3:
            discarded = CardDiscarded(actor, {"not", "JSON"}, "loot", "test")
            return StepResult(events=(*result.events, discarded))
        return result

    steps = 0
    monkeypatch.setattr(Game, "step", unreadable_third_step)
    result = diagnostics.run_seed(0, 5, keep_trace=keep_trace)
    summary = result.summary
    assert (summary["outcome"], summary["commands"]) == ("error", 2)
    assert summary["error"]["type"] == "TypeError"
    assert summary["error"]["command_index"] == 3
    assert summary["error"]["attempted"]["command"]["kind"] == "PASS"
    assert sum(summary["command_counts"].values()) == 2
    assert len(result.trace) == (3 if keep_trace else 0)
    assert summary["final"] is not None


def test_first_divergence_reports_boundary():
    a = diagnostics.Run({}, [{"setup": []}, {"actor": "P1"}])
    b = diagnostics.Run({}, [{"setup": []}, {"actor": "P2"}])
    assert diagnostics.first_divergence(a, b)["boundary"] == 1


def test_hand_limit_discards_instead_of_destroying_cards():
    player = PlayerState(player_id=PlayerId("P1"), hp=2, max_hp=2)
    cards = [CardRef(InstanceId(f"loot-{i}"), LOOT_COIN) for i in range(12)]
    game = setup_game(
        GameState.from_players([player]),
        loot_cards=cards,
        treasure_cards=[],
        monster_cards=[],
        starting_hand_size=12,
        rng=RNG(seed=0),
        check_conservation=True,
    )
    reach_action(game)
    excess = list(player.hand[10:])
    result = complete_turn(game)
    assert len(player.hand) == 10
    assert game.zones.loot_discard.cards == excess
    assert len([e for e in result.events if isinstance(e, CardDiscarded)]) == 2
    game.assert_card_conservation()


def test_diagnostic_preserves_original_error_when_final_summary_fails(
    monkeypatch, tmp_path
):
    original_summary = diagnostics._summary

    def broken_summary(game):
        if game.state.phase.value == "ACTION":
            raise RuntimeError("secondary snapshot failure")
        return original_summary(game)

    def failing_policy(view):
        if view.phase.value == "ACTION":
            raise ValueError("primary policy failure")
        return PassPriority()

    monkeypatch.setattr(diagnostics, "_summary", broken_summary)
    monkeypatch.setattr(diagnostics, "choose_command", failing_policy)
    report = diagnostics.run_panel([0], 5, output=tmp_path)
    row = report["results"][0]
    assert row["outcome"] == "error" and row["commands"] == 4
    assert row["error"]["message"] == "primary policy failure"
    assert row["error"]["summary_error"]["message"] == "secondary snapshot failure"
    assert row["final"] is None
    assert report["divergences"] == []
    evidence = json.loads((tmp_path / "seed-0.json").read_text())
    assert len(evidence["first"]["trace"]) == 5  # setup and two two-seat pass cycles
    assert evidence["first"]["summary"]["error"] == row["error"]
    assert (tmp_path / "report.json").exists()


def test_final_summary_failure_alone_is_an_error(monkeypatch):
    original_summary = diagnostics._summary

    def broken_summary(game):
        if game.state.phase.value == "ACTION":
            raise RuntimeError("snapshot failure")
        return original_summary(game)

    monkeypatch.setattr(diagnostics, "_summary", broken_summary)
    result = diagnostics.run_seed(0, 4)
    assert result.summary["outcome"] == "error"
    assert result.summary["error"]["stage"] == "final_summary"
    assert result.summary["final"] is None
