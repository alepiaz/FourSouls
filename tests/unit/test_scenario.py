import json

import pytest

from foursouls.scenario import capture, main, replay


def test_scenario_cli_round_trip_and_divergence(tmp_path, monkeypatch, capsys):
    path = tmp_path / "combat.json"
    monkeypatch.setattr("sys.argv", ["scenario", "capture", str(path)])
    assert main() == 0
    with pytest.raises(SystemExit, match="2"):
        main()
    monkeypatch.setattr("sys.argv", ["scenario", "replay", str(path)])
    assert main() == 0
    assert "Replay matched." in capsys.readouterr().out
    fixture = json.loads(path.read_text(encoding="utf-8"))
    assert any(
        event["name"] == "DamageDealt"
        for entry in fixture["trace"]
        for event in entry.get("events", [])
    )
    fixture["trace"][1]["actor"] = "wrong"
    path.write_text(json.dumps(fixture), encoding="utf-8")
    assert main() == 1
    assert json.loads(capsys.readouterr().out)["boundary"] == 1


@pytest.mark.parametrize(
    ("field", "value", "boundary"),
    [("final_state", "wrong", "final"), ("version", 0, None), ("trace", [], None)],
)
def test_scenario_rejects_mismatches(field, value, boundary):
    fixture = capture(seed=0, commands=12)
    fixture[field] = value
    if boundary is None:
        with pytest.raises(ValueError):
            replay(fixture)
    else:
        assert replay(fixture)["boundary"] == boundary


def test_capture_rejects_unbounded_request():
    with pytest.raises(ValueError, match="commands must be between"):
        capture(seed=0, commands=0)
