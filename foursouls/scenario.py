"""Capture and replay a bounded trace of a named game profile."""

import argparse
import json
from dataclasses import asdict, is_dataclass
from pathlib import Path

from foursouls.diagnostics import (
    CAP,
    DEFAULT_PROFILE,
    Run,
    _check_board,
    _digest,
    _json,
    _revision,
    _summary,
    run_seed,
)
from foursouls.profiles import PROFILES, build_game, get_profile

VERSION = 1


def _matches_command(command: object, encoded: str) -> bool:
    return (
        is_dataclass(command)
        and not isinstance(command, type)
        and _json(asdict(command)) == encoded
    )


def _matching_commands(game, recorded):
    encoded = _json(recorded)
    return [
        command
        for command in game.legal_commands()
        if _matches_command(command, encoded)
    ]


def _replay(profile, seed, trace):
    game = build_game(profile, seed=seed, check_conservation=True)
    _check_board(game)
    yield {
        "setup": [asdict(event) for event in game.log.events],
        "state": _digest(_summary(game)),
    }
    for entry in trace[1:]:
        actor = game.acting_seat
        matching = _matching_commands(game, entry["command"])
        if actor != entry["actor"] or len(matching) != 1:
            yield {"actor": actor, "error": "recorded command is not uniquely legal"}
            return
        actual = {"actor": actor, "command": entry["command"]}
        if game.pending_decision is not None:
            actual["decision"] = asdict(game.pending_decision)
        if _json(actual) != _json({k: v for k, v in entry.items() if k != "events"}):
            yield actual
            return
        result = game.step(matching[0], actor=actor)
        _check_board(game)
        yield {**actual, "events": [asdict(event) for event in result.events]}
    yield _digest(_summary(game))


def as_scenario(run: Run, profile_id: str):
    """Wrap a finished run in the format that ``replay`` reads."""
    return {
        "version": VERSION,
        "profile": profile_id,
        "revision": _revision(),
        "seed": run.summary["seed"],
        "trace": run.trace,
        "final_state": run.summary["final_sha256"],
    }


def capture(seed: int, commands: int, profile_id: str = DEFAULT_PROFILE):
    if not 1 <= commands <= CAP:
        raise ValueError(f"commands must be between 1 and {CAP}")
    run = run_seed(seed, cap=commands, profile_id=profile_id)
    if run.summary["error"] is not None:
        raise ValueError(f"capture failed: {run.summary['error']}")
    return as_scenario(run, profile_id)


def replay(fixture):
    """Return the first mismatching boundary, or None for a matching trace."""
    if fixture["version"] != VERSION:
        raise ValueError("unsupported scenario version")
    profile = get_profile(fixture["profile"])
    trace = fixture["trace"]
    if not 2 <= len(trace) <= CAP + 1:
        raise ValueError("scenario must contain setup and a bounded command trace")
    actual_entries = _replay(profile, fixture["seed"], trace)
    for boundary, expected in enumerate(trace):
        actual = next(actual_entries, None)
        if _json(expected) != _json(actual):
            return {"boundary": boundary, "expected": expected, "actual": actual}
    actual_state = next(actual_entries, None)
    if fixture["final_state"] != actual_state:
        return {
            "boundary": "final",
            "expected": fixture["final_state"],
            "actual": actual_state,
        }
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    record = actions.add_parser("capture")
    record.add_argument("path", type=Path)
    record.add_argument("--seed", type=int, default=0)
    record.add_argument("--commands", type=int, default=60)
    record.add_argument("--profile", choices=PROFILES, default=DEFAULT_PROFILE)
    play = actions.add_parser("replay")
    play.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "capture":
            fixture = capture(args.seed, args.commands, args.profile)
            with args.path.open("x", encoding="utf-8") as output:
                output.write(_json(fixture) + "\n")
            return 0
        fixture = json.loads(args.path.read_text(encoding="utf-8"))
        difference = replay(fixture)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"{error}\n")
    print(_json(difference) if difference else "Replay matched.")
    return int(difference is not None)


if __name__ == "__main__":
    raise SystemExit(main())
