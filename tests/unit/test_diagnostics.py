"""The diagnostic contract, independently of the full CI panel."""
from foursouls import diagnostics
from foursouls.cards.loot import LOOT_COIN
from foursouls.engine.events import CardDiscarded
from foursouls.engine.rng import RNG
from foursouls.model.commands import AttackMonster, EndTurn, PassPriority
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game


def test_short_panel_replays_and_records_cap(tmp_path):
    report = diagnostics.run_panel([0], 2, output=tmp_path)
    assert report["totals"] == {"wins": 0, "caps": 1, "errors": 0, "commands": 2}
    assert report["divergences"] == []
    assert report["historical"] is None
    assert (tmp_path / "report.json").exists()
    assert (tmp_path / "seed-0.json").exists()


def test_diagnostic_detects_illegal_policy(monkeypatch):
    monkeypatch.setattr(diagnostics, "choose_command", lambda game: AttackMonster(99))
    result = diagnostics.run_seed(0, 2)
    assert result.summary["outcome"] == "error"
    assert result.summary["commands"] == 0
    assert "illegal command" in result.summary["error"]["message"]
    assert result.summary["error"]["attempted"]["command"]["slot_index"] == 99


def test_first_divergence_reports_boundary():
    a = diagnostics.Run({}, [{"setup": []}, {"actor": "P1"}])
    b = diagnostics.Run({}, [{"setup": []}, {"actor": "P2"}])
    assert diagnostics.first_divergence(a, b)["boundary"] == 1


def test_hand_limit_discards_instead_of_destroying_cards():
    player = PlayerState(player_id=PlayerId("P1"), hp=2, max_hp=2)
    cards = [CardRef(InstanceId(f"loot-{i}"), LOOT_COIN) for i in range(12)]
    game = setup_game(GameState.from_players([player]), loot_cards=cards,
                      treasure_cards=[], monster_cards=[], starting_hand_size=12,
                      rng=RNG(seed=0), check_conservation=True)
    game.step(PassPriority())
    excess = list(player.hand[10:])
    result = game.step(EndTurn())
    assert len(player.hand) == 10
    assert game.zones.loot_discard.cards == excess
    assert len([e for e in result.events if isinstance(e, CardDiscarded)]) == 2
    game.assert_card_conservation()
