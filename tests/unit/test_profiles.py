"""A profile ID defines the same game for the CLI, diagnostics and replay."""

import json
import subprocess
import sys
from dataclasses import replace

import pytest

from foursouls import diagnostics, profiles, scenario
from foursouls.cards.characters import CAIN, EVE, ISAAC, MAGDALENE
from foursouls.cards.loot import LOOT_COIN
from foursouls.cli.app import build_demo_game
from foursouls.engine.rng import RNG
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.profiles import MIXED_EDITION_DEMO, PROFILES, build_game, get_profile
from foursouls.rulesets.common.setup import setup_game

VARIANT = replace(MIXED_EDITION_DEMO, profile_id="test-variant", starting_cents=3)


@pytest.fixture
def variant(monkeypatch):
    monkeypatch.setitem(PROFILES, VARIANT.profile_id, VARIANT)
    return VARIANT.profile_id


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


def test_reports_name_the_selected_profile_and_balance(tmp_path, variant):
    demo = diagnostics.run_panel([0], 2, output=tmp_path / "demo")
    other = diagnostics.run_panel([0], 2, output=tmp_path / "other", profile_id=variant)
    assert demo["profile"]["profile"] == "mixed-edition-demo"
    assert demo["profile"]["starting_cents"] == 0
    assert other["profile"]["profile"] == variant
    assert other["profile"]["starting_cents"] == 3
    assert [p["cents"] for p in other["results"][0]["final"]["players"]] == [3, 3]
    assert not demo["divergences"] and not other["divergences"]


def test_command_line_selects_the_profile(tmp_path, monkeypatch, variant):
    path = tmp_path / "trace.json"
    options = ["--profile", variant]
    monkeypatch.setattr(
        "sys.argv", ["tool", "capture", str(path), "--commands", "2", *options]
    )
    assert scenario.main() == 0
    assert json.loads(path.read_text(encoding="utf-8"))["profile"] == variant
    monkeypatch.setattr(
        "sys.argv",
        ["tool", "--seed", "0", "--cap", "2", "--output", str(tmp_path), *options],
    )
    assert diagnostics.main() == 0
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["profile"]["profile"] == variant


def test_replay_uses_the_recorded_profile(variant):
    fixture = scenario.capture(seed=0, commands=4, profile_id=variant)
    assert fixture["profile"] == variant
    assert scenario.replay(fixture) is None
    fixture["profile"] = MIXED_EDITION_DEMO.profile_id
    assert scenario.replay(fixture)["boundary"] == 0


def test_diagnostics_and_replay_do_not_load_the_cli():
    code = (
        "import sys, foursouls.diagnostics, foursouls.scenario\n"
        "assert not [name for name in sys.modules if name.startswith('foursouls.cli')]"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
