"""A profile ID defines the same game for the CLI, diagnostics and replay."""

import json
import subprocess
import sys
from dataclasses import replace

import pytest

from foursouls import diagnostics, profiles, scenario
from foursouls.cards.characters import CAIN, EVE, ISAAC, MAGDALENE
from foursouls.cards.loot import LOOT_COIN
from foursouls.cli import app
from foursouls.cli.app import build_demo_game
from foursouls.engine.rng import RNG
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.profiles import (
    MIXED_EDITION_DEMO,
    MIXED_EDITION_DEMO_3C,
    build_game,
    get_profile,
)
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import reach_action

THREE_CENTS_ID = "mixed-edition-demo-3c"


def _characters(game):
    return [
        game.state.get_player(seat).character.card_ref for seat in game.state.turn_order
    ]


def test_demo_profile_starts_at_zero_cents_with_the_first_seat():
    game = build_demo_game(["A", "B", "C", "D", "E"], check_conservation=True)
    assert game.state.active_player_id == "A"
    assert [player.cents for player in game.state.players.values()] == [0] * 5
    assert _characters(game) == [
        CardRef(InstanceId(f"char-{seat}"), card_id)
        for seat, card_id in enumerate((ISAAC, MAGDALENE, CAIN, EVE, ISAAC))
    ]


def test_every_profile_field_reaches_the_game():
    profile = replace(
        MIXED_EDITION_DEMO,
        loot=((LOOT_COIN, 30),),
        seats=("A", "B", "C"),
        characters=(EVE, CAIN),
        starting_seat=1,
        starting_hand_size=4,
        shop_size=3,
        monster_slot_count=1,
        starting_cents=5,
    )
    game = build_game(profile, seed=1, check_conservation=True)
    players = [game.state.get_player(seat) for seat in game.state.turn_order]
    assert game.state.turn_order == ["A", "B", "C"]
    assert game.state.active_player_id == "B"
    assert [ref.card_id for ref in _characters(game)] == [EVE, CAIN, EVE]
    assert [player.cents for player in players] == [5, 5, 5]
    assert [len(player.hand) for player in players] == [4, 4, 4]
    assert {ref.card_id for player in players for ref in player.hand} == {LOOT_COIN}
    assert len(game.zones.loot_deck) == 30 - 12
    assert len(game.zones.shop_slots.slots) == 3
    assert len(game.zones.monster_slots.slots) == 1


def test_three_cent_profile_differs_from_the_demo_only_in_id_and_balance():
    assert get_profile(THREE_CENTS_ID) is MIXED_EDITION_DEMO_3C
    back_to_zero = replace(
        MIXED_EDITION_DEMO_3C,
        profile_id=MIXED_EDITION_DEMO.profile_id,
        starting_cents=0,
    )
    assert MIXED_EDITION_DEMO_3C.starting_cents == 3
    assert back_to_zero == MIXED_EDITION_DEMO


@pytest.mark.parametrize("names", [["A", "B"], ["A", "B", "C", "D"]])
def test_new_cli_games_deal_three_loot_and_three_cents(names, monkeypatch, capsys):
    games = []
    answers = iter([str(len(names)), *names, "7"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(app, "_play", lambda game, debug: games.append(game))
    app.run()
    (game,) = games
    assert next(answers, None) is None
    assert game.state.turn_order == names
    demo = build_demo_game(names, seed=7)

    def hands(source):
        return [source.state.get_player(seat).hand for seat in names]

    def cents():
        return [game.state.get_player(seat).cents for seat in names]

    assert hands(game) == hands(demo)  # the prompted seed, and the demo decks
    assert [len(hand) for hand in hands(game)] == [3] * len(names)
    assert cents() == [3] * len(names)
    reach_action(game)
    assert [len(hand) for hand in hands(game)] == [4] + [3] * (len(names) - 1)
    assert cents() == [3] * len(names)


def test_direct_setup_callers_keep_their_own_balances():
    players = [
        PlayerState(player_id=PlayerId(name), max_hp=2, hp=2, cents=cents)
        for name, cents in (("P1", 0), ("P2", 9))
    ]
    game = setup_game(
        GameState.from_players(players),
        loot_cards=MIXED_EDITION_DEMO.deck("loot"),
        treasure_cards=MIXED_EDITION_DEMO.deck("treasure"),
        monster_cards=MIXED_EDITION_DEMO.deck("monster"),
        rng=RNG(seed=0),
        check_conservation=True,
    )
    assert [player.cents for player in game.state.players.values()] == [0, 9]


def test_unknown_profile_is_rejected_before_setup(tmp_path, monkeypatch):
    fixture = scenario.capture(seed=0, commands=2)
    fixture["profile"] = "unknown"

    def unexpected_setup(*args, **kwargs):
        pytest.fail("setup ran for an unknown profile")

    monkeypatch.setattr(profiles, "setup_game", unexpected_setup)
    output = tmp_path / "report"
    for attempt in (
        lambda: get_profile("unknown"),
        lambda: diagnostics.run_seed(0, 2, "unknown"),
        lambda: diagnostics.run_panel([0], 2, output=output, profile_id="unknown"),
        lambda: scenario.capture(seed=0, commands=2, profile_id="unknown"),
        lambda: scenario.replay(fixture),
        lambda: scenario.replay({**fixture, "profile": ["unknown"]}),
    ):
        with pytest.raises(ValueError, match="unknown game profile"):
            attempt()
    assert not output.exists()


@pytest.mark.parametrize(
    ("module", "arguments"),
    [(diagnostics, ["--output"]), (scenario, ["capture"])],
)
def test_command_line_rejects_an_unknown_profile(
    module, arguments, tmp_path, monkeypatch, capsys
):
    path = tmp_path / "result"
    monkeypatch.setattr(
        "sys.argv", ["tool", *arguments, str(path), "--profile", "unknown"]
    )
    with pytest.raises(SystemExit, match="2"):
        module.main()
    assert "invalid choice: 'unknown'" in capsys.readouterr().err
    assert not path.exists()


def test_reports_name_the_selected_profile_and_balance(tmp_path):
    demo = diagnostics.run_panel([0], 2, output=tmp_path / "demo")
    other = diagnostics.run_panel(
        [0], 2, output=tmp_path / "other", profile_id=THREE_CENTS_ID
    )
    assert demo["profile"]["profile"] == "mixed-edition-demo"
    assert demo["profile"]["starting_cents"] == 0
    assert other["profile"]["profile"] == THREE_CENTS_ID
    assert other["profile"]["starting_cents"] == 3
    assert [p["cents"] for p in other["results"][0]["final"]["players"]] == [3, 3]
    assert not demo["divergences"] and not other["divergences"]


def test_only_the_fixed_panel_is_compared_with_the_historical_totals(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(diagnostics, "SEEDS", (0,))
    monkeypatch.setattr(diagnostics, "CAP", 2)
    demo = diagnostics.run_panel([0], 2, output=tmp_path / "demo")
    assert demo["historical"] == diagnostics.HISTORICAL
    assert demo["delta"]["commands"] == 2 - diagnostics.HISTORICAL["commands"]
    for seeds, cap, profile_id in (
        ([0], 2, THREE_CENTS_ID),
        ([1], 2, MIXED_EDITION_DEMO.profile_id),
        ([0], 1, MIXED_EDITION_DEMO.profile_id),
    ):
        report = diagnostics.run_panel(
            seeds, cap, output=tmp_path / "other", profile_id=profile_id
        )
        assert report["historical"] is None
        assert "delta" not in report


def test_command_line_selects_the_profile(tmp_path, monkeypatch):
    path = tmp_path / "trace.json"
    options = ["--profile", THREE_CENTS_ID]
    monkeypatch.setattr(
        "sys.argv", ["tool", "capture", str(path), "--commands", "2", *options]
    )
    assert scenario.main() == 0
    assert json.loads(path.read_text(encoding="utf-8"))["profile"] == THREE_CENTS_ID
    monkeypatch.setattr(
        "sys.argv",
        ["tool", "--seed", "0", "--cap", "2", "--output", str(tmp_path), *options],
    )
    assert diagnostics.main() == 0
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["profile"]["profile"] == THREE_CENTS_ID


def test_replay_uses_the_recorded_profile():
    fixture = scenario.capture(seed=0, commands=60, profile_id=THREE_CENTS_ID)
    assert fixture["profile"] == THREE_CENTS_ID
    assert scenario.replay(fixture) is None
    fixture["profile"] = MIXED_EDITION_DEMO.profile_id
    assert scenario.replay(fixture)["boundary"] == 0


def test_diagnostics_and_replay_do_not_load_the_cli():
    code = (
        "import sys, foursouls.diagnostics, foursouls.scenario\n"
        "assert not [name for name in sys.modules if name.startswith('foursouls.cli')]"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
