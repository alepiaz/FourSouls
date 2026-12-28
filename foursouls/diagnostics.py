"""Bounded deterministic Demo Pack diagnostics; not the R18 research runner."""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
from collections import Counter, deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from enum import Enum
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

from agents.combat_bot import choose_command
from agents.scoring_bot import scoring_policy
from foursouls.engine.conservation import physical_locations
from foursouls.engine.events import GameWon, MonsterDied, RollPlaced, SoulGranted
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    AttackMonster,
    AttackMonsterDeck,
    DeclareAttack,
    EndTurn,
)
from foursouls.profiles import (
    MIXED_EDITION_DEMO,
    MIXED_EDITION_DEMO_3C,
    PROFILES,
    build_game,
    get_profile,
)

if TYPE_CHECKING:
    from agents.registry import Policy
    from foursouls.engine.continuation import Continuation
    from foursouls.engine.events import Event
    from foursouls.engine.game_loop import Game
    from foursouls.model.commands import Command

SEEDS = tuple(range(20))
CAP = 4000
TAIL = 200  # last commands that explain why a game reached its cap
DEFAULT_PROFILE = MIXED_EDITION_DEMO.profile_id
# What each game of the fixed panel must give: DEFAULT_PROFILE, SEEDS and CAP.
EXPECTED_PANEL = Path(__file__).parent / "data" / "fixed_panel.json"
# The games of a run, never named like the expected file: no output overwrites it.
ACTUAL_PANEL = "actual_panel.json"
EXPECTED_FIELDS = ("seed", "commands", "winner", "trace_sha256", "final_sha256")


@dataclass(frozen=True)
class Panel:
    """A set of seeded games with expected values in the repository."""

    expected: Path
    profile_id: str
    seeds: tuple[int, ...]
    cap: int
    policy_name: str  # recorded in the report
    # Builds the policy of one seat. None is the combat policy, which draws nothing.
    policy: Callable[[RNG], Policy] | None = None
    fields: tuple[str, ...] = EXPECTED_FIELDS

    def policies(self, seats: Sequence[str], seed: int) -> dict[str, Policy] | None:
        """Give every seat a new policy, with an RNG that is not the referee's."""
        if self.policy is None:
            return None
        return {
            seat: self.policy(RNG(seed=1000 * seed + position))
            for position, seat in enumerate(seats)
        }


PANELS = {
    "fixed": Panel(
        EXPECTED_PANEL,
        DEFAULT_PROFILE,
        SEEDS,
        CAP,
        "agents.combat_bot.choose_command",
    ),
    # Its games buy, use items and play loot, which the combat bot never does. Seed 0
    # is left out, because one of its policies would share the referee's seed.
    "scoring": Panel(
        EXPECTED_PANEL.with_name("scoring_panel.json"),
        MIXED_EDITION_DEMO_3C.profile_id,
        tuple(range(1, 11)),
        CAP,
        "agents.scoring_bot.scoring_policy",
        scoring_policy,
        (*EXPECTED_FIELDS, "command_counts"),
    ),
}


def _json(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        default=lambda obj: obj.value if isinstance(obj, Enum) else _unsupported(obj),
    )


def _unsupported(obj):
    raise TypeError(f"unsupported diagnostic value: {type(obj).__name__}")


def _digest(value):
    return sha256(_json(value).encode()).hexdigest()


def _monster(monster, *, arena_delta=0):
    from foursouls.engine.monster_stats import (
        monster_attack,
        monster_evasion,
        monster_max_hp,
    )

    if monster is None:
        return None
    # No callbacks, memory addresses or mutable registry objects in a digest.
    return {
        "ref": asdict(monster.card_ref),
        "hp": monster.current_hp,
        "max_hp": monster_max_hp(monster),
        "evade": monster_evasion(monster, arena_delta=arena_delta),
        "attack": monster_attack(monster),
        "prevent_damage": monster.prevent_damage,
        "prevent_damage_instances": monster.prevent_damage_instances,
        "event": monster.is_event,
        "soul": monster.has_soul,
        "entry": monster.zone_entry_id,
        **({"reward_coin_roll": True} if monster.reward_coin_roll else {}),
        **(
            {"capped_shields": monster.capped_shields} if monster.capped_shields else {}
        ),
    }


def _held_deaths(game):
    from foursouls.rulesets.common.combat import PlayerDeathFrame

    frames = []
    for frame in game.death_frames:
        snapshot: dict[str, object] = {"prior_entries": sorted(frame.prior_entries)}
        if isinstance(frame, PlayerDeathFrame):
            snapshot.update(
                player=frame.player_id,
                item=asdict(frame.item) if frame.item is not None else None,
                loot=asdict(frame.loot) if frame.loot is not None else None,
                item_selected=frame.item_selected,
                loot_selected=frame.loot_selected,
            )
        else:
            snapshot.update(
                slot=frame.slot_index,
                monster=_monster(frame.monster),
                recipient=frame.recipient_id,
                rewards_committed=frame.rewards_committed,
                **(
                    {"reward_multiplier": frame.reward_multiplier}
                    if frame.reward_multiplier != 1
                    else {}
                ),
                **(
                    {"reward_roll": asdict(frame.reward_roll)}
                    if frame.reward_roll
                    else {}
                ),
                reward_listeners=[
                    ability.instance_id for ability in frame.reward_listeners
                ],
            )
        frames.append(snapshot)
    return {"held_deaths": frames} if frames else {}


def _item_payment(game):
    payment = game.item_payment
    if payment is None:
        return {}
    return {
        "item_payment": {
            "activation": asdict(payment.command),
            "destroy": [asdict(target) for target in payment.destroy],
            "give": [asdict(target) for target in payment.give],
        }
    }


def _purchase_window(game):
    # Only while one is open, so this adds nothing to the digest of other states.
    windows = {
        "purchase_declared": game.purchase_declared,
        "purchase_choice": game.purchase_choice_pending,
    }
    return {name: True for name, is_open in windows.items() if is_open}


def _player_summary(player):
    snapshot = asdict(player)
    if not snapshot["applied_max_hp_delta"]:
        del snapshot["applied_max_hp_delta"]
    if not snapshot["curses"]:
        del snapshot["curses"]
    if not snapshot["capped_shields"]:
        del snapshot["capped_shields"]
    return snapshot


def _summary(game, *, continuation: Continuation | None = None):
    from foursouls.engine.monster_stats import arena_evasion_delta

    zones = game.zones
    arena_delta = arena_evasion_delta(zones.monster_slots.slots)
    decision = game.pending_decision
    frames = (
        continuation.frames() if continuation is not None else game.execution_frames()
    )
    rolls = game.pending_rolls()
    return {
        **({"execution": [asdict(frame) for frame in frames]} if frames else {}),
        **({"rolls": [asdict(roll) for roll in rolls]} if rolls else {}),
        **({"pending_decision": asdict(decision)} if decision is not None else {}),
        **_item_payment(game),
        "turn": game.state.turn_number,
        "phase": game.state.phase.value,
        "active": game.state.active_player_id,
        "priority": game.priority.current(),
        "passed": sorted(game.priority.passed),
        "game_over": game.game_over,
        "flags": asdict(game.state.turn_flags),
        "players": [
            _player_summary(game.state.get_player(pid)) for pid in game.state.turn_order
        ],
        "board": [
            _monster(m, arena_delta=arena_delta) for m in zones.monster_slots.slots
        ],
        "covered": [
            [_monster(m) for m in pile] for pile in zones.monster_slots.covered
        ],
        "deck_sizes": {
            name: len(getattr(zones, name))
            for name in (
                "loot_deck",
                "treasure_deck",
                "monster_deck",
                "loot_discard",
                "treasure_discard",
                "monster_discard",
            )
        },
        "physical_locations": [
            (loc, asdict(ref)) for loc, ref in physical_locations(game)
        ],
        "pending_reveal": asdict(game.pending_deck_attack)
        if game.pending_deck_attack
        else None,
        "windows": {
            "start_loot": game.start_loot_pending,
            "end_declared": game.end_declared,
            "end_cleanup": game.end_cleanup_pending,
            "active_death_cleanup": game.active_death_cleanup_pending,
            "attack_declared": game.attack_declared,
            "attack_target": game.attack_target_pending,
            **_purchase_window(game),
        },
        **_held_deaths(game),
        "pending_refills": sorted(game.pending_monster_refills),
        "pending_triggers": len(game.ability_engine.trigger_queue),
        "stack": [
            {
                "id": item.stack_id,
                "controller": item.controller_id,
                "label": item.label,
                "effect": type(item.effect).__name__,
                "metadata": asdict(item.metadata),
            }
            for item in game.stack.items()
        ],
        "combat": asdict(game.combat) if game.combat is not None else None,
        "legal": [asdict(cmd) for cmd in game.legal_commands()],
    }


def _has_open_rules_window(game):
    return (
        not game.stack.empty()
        or game.pending_deck_attack is not None
        or game.pending_decision is not None
    )


def _check_board(game):
    from foursouls.rulesets.common.combat import has_monster_refill_supply

    # A slot can stay vacant when there is no monster to fill it.
    if game.game_over or _has_open_rules_window(game):
        return
    zones = game.zones
    if zones.monster_slots.empty_indices() and has_monster_refill_supply(game):
        raise AssertionError("ordinary-event vacancy with eligible monster supply")
    if any(m is not None and m.is_event for m in zones.monster_slots.slots):
        raise AssertionError("event stranded in slot without a stack window")
    if game.pending_monster_refills:
        raise AssertionError("unserviced monster refill at quiescent boundary")


def _declined_deck_attack(game, command):
    if not isinstance(command, EndTurn):
        return False
    from foursouls.rulesets.common.legality import attack_targets

    targets, _ = attack_targets(game)
    return targets == [AttackMonsterDeck()]


def _combat_progress(command, events):
    return isinstance(
        command, (DeclareAttack, AttackMonster, AttackMonsterDeck)
    ) or any(isinstance(event, RollPlaced) for event in events)


@dataclass
class Run:
    summary: dict
    trace: list[dict]  # empty when the run kept only its summary


class _Trace:
    """Digest entries as they arrive, and keep them only when asked.

    The digest is the ``_digest`` of the whole list, kept or not.
    """

    def __init__(self, *, keep: bool) -> None:
        self.entries: list[dict] = []
        self.tail: deque[str] = deque(maxlen=TAIL)  # kinds of the last commands
        self._keep = keep
        self._sha256 = sha256(b"[")
        self._separator = b""

    def append(self, entry: dict) -> None:
        # Encode first, so an entry that cannot be digested is not recorded at all.
        self._sha256.update(self._separator + _json(entry).encode())
        self._separator = b","
        if "command" in entry:
            self.tail.append(entry["command"]["kind"])
        if self._keep:
            self.entries.append(entry)

    def digest(self) -> str:
        whole = self._sha256.copy()
        whole.update(b"]")
        return whole.hexdigest()


class Watcher:
    """Follow a game without changing it. This one records nothing.

    It reads the whole game, hidden cards too, so nothing goes from it to a policy.
    """

    def start(self, game: Game) -> None:
        """See the game after its setup."""

    def before(self, game: Game, legal: Sequence[Command], command: Command) -> None:
        """See a legal choice, with everything that was offered."""

    def after(self, game: Game, events: Sequence[Event]) -> None:
        """See the result of the last choice."""


NO_WATCHER = Watcher()


def _ask_policy(game, policies: Mapping[str, Policy] | None):
    """Ask the acting seat's policy, which receives only that seat's view."""
    seat = game.acting_seat
    policy = choose_command if policies is None else policies[seat]
    return seat, policy(game.observe(seat))


def run_seed(
    seed: int,
    cap: int = CAP,
    profile_id: str = DEFAULT_PROFILE,
    policies: Mapping[str, Policy] | None = None,
    *,
    keep_trace: bool = True,
    watcher: Watcher = NO_WATCHER,
) -> Run:
    """Play one bounded game and digest its ordered commands and events.

    ``policies`` gives every seat its policy. Without it, all seats use the combat
    policy of the fixed panel. Without ``keep_trace`` the run has the same summary,
    but the trace is dropped as the game goes on. ``watcher`` follows the game.
    """
    if cap < 1:
        raise ValueError("cap must be positive")
    game_profile = get_profile(profile_id)
    game = None
    trace = _Trace(keep=keep_trace)
    error = None
    winners: list[str] = []
    attempted = None
    counts = Counter()
    last_death = last_soul = None
    last_declined_deck = None
    declined_deck = 0
    last_progress = 0
    completed = 0
    try:
        game = build_game(game_profile, seed=seed, check_conservation=True)
        trace.append(
            {
                "setup": [asdict(e) for e in game.log.events],
                "state": _digest(_summary(game)),
            }
        )
        _check_board(game)
        watcher.start(game)
        for index in range(1, cap + 1):
            if game.game_over:
                break
            legal = game.legal_commands()
            if not legal:
                raise AssertionError("no legal commands before game over")
            actor, cmd = _ask_policy(game, policies)
            attempted = {"actor": actor, "command": asdict(cmd)}
            if game.pending_decision is not None:
                attempted["decision"] = asdict(game.pending_decision)
            if cmd not in legal:
                raise AssertionError(f"policy selected illegal command: {cmd}")
            if _declined_deck_attack(game, cmd):
                declined_deck += 1
                last_declined_deck = index
            watcher.before(game, legal, cmd)
            result = game.step(cmd, actor=actor)
            watcher.after(game, result.events)
            trace.append({**attempted, "events": [asdict(e) for e in result.events]})
            completed = index
            counts[cmd.kind] += 1
            attempted = None
            for event in result.events:
                if isinstance(event, GameWon):
                    winners.append(event.player_id)
                elif isinstance(event, MonsterDied):
                    last_death = index
                elif isinstance(event, SoulGranted):
                    last_soul = index
            if _combat_progress(cmd, result.events):
                last_progress = index
            _check_board(game)
        if game.game_over and not winners:
            raise AssertionError("game_over without GameWon")
    except Exception as exc:
        error = {
            "type": type(exc).__name__,
            "message": str(exc),
            "attempted": attempted,
            "command_index": completed + (attempted is not None),
        }
    final = None
    if game is not None:
        try:
            final = _summary(game)
            # A summary may also fail at serialization, not just extraction.
            _json(final)
        except Exception as exc:
            final = None
            summary_error = {"type": type(exc).__name__, "message": str(exc)}
            if error is None:
                error = {
                    **summary_error,
                    "attempted": attempted,
                    "command_index": completed,
                    "stage": "final_summary",
                }
            else:
                error["summary_error"] = summary_error
    status = "tie" if len(winners) > 1 else "win" if winners else "cap"
    if error is not None:
        status = "error"
    reason = None
    owner = None
    if status == "cap":
        tail = Counter(trace.tail)
        if final["deck_sizes"]["monster_deck"] == 0 and all(
            m is None for m in final["board"]
        ):
            reason, owner = "exhausted_monster_supply", "R20.1 deck recycling"
        elif (
            last_declined_deck is not None
            and last_declined_deck > completed - TAIL
            and not (
                tail["ATTACK_MONSTER"]
                or tail["ATTACK_MONSTER_DECK"]
                or tail["DECLARE_ATTACK"]
            )
        ):
            reason, owner = "policy_declines_optional_deck_attack", "R19 combat policy"
        elif last_progress > completed - TAIL:
            reason, owner = (
                "continued_combat_at_cap_review_required",
                "Demo cap review / R19",
            )
        else:
            reason, owner = "unexplained_no_combat_progress", "Demo referee review"
        cap_evidence = {
            "tail_commands": dict(tail),
            "last_monster_death": last_death,
            "last_soul_grant": last_soul,
            "last_combat_command": last_progress,
            "declined_deck_attacks": declined_deck,
            "last_declined_deck": last_declined_deck,
        }
    else:
        cap_evidence = None
    return Run(
        {
            "seed": seed,
            "cap": cap,
            "commands": completed,
            "outcome": status,
            "winner": winners[0] if len(winners) == 1 else None,
            "tied_players": winners if len(winners) > 1 else [],
            "error": error,
            "cap_reason": reason,
            "owner": owner,
            "cap_evidence": cap_evidence,
            "command_counts": dict(counts),
            "trace_sha256": trace.digest(),
            "final_sha256": _digest(final),
            "final": final,
        },
        trace.entries,
    )


def first_divergence(first: Run, second: Run):
    for index, (left, right) in enumerate(zip(first.trace, second.trace)):
        if _json(left) != _json(right):
            return {"boundary": index, "first": left, "second": right}
    if len(first.trace) != len(second.trace):
        index = min(len(first.trace), len(second.trace))
        return {
            "boundary": index,
            "first": first.trace[index : index + 1],
            "second": second.trace[index : index + 1],
        }
    if _json(first.summary) != _json(second.summary):
        return {"boundary": "final", "first": first.summary, "second": second.summary}
    return None


def _revision():
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
            cwd=Path(__file__).parent,  # the code that runs, wherever it runs from
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unavailable"


def _expected_panel(panel: Panel, profile):
    """Read the expected games, or return None for a run that is not the whole panel."""
    run = (profile["profile"], tuple(profile["seeds"]), profile["cap"])
    if run != (panel.profile_id, panel.seeds, panel.cap):
        return None
    expected = json.loads(panel.expected.read_text(encoding="utf-8"))
    if [row["seed"] for row in expected] != list(panel.seeds):
        raise ValueError(f"{panel.expected} must have one row for each panel seed")
    return expected


def _panel_changes(expected, results, output, fields=EXPECTED_FIELDS):
    """List the games that differ from the expected ones, in seed order.

    The games of this run are saved in the output directory, in the same format.
    Nothing here writes the expected file: only a person replaces it, on purpose.
    """
    if expected is None:
        return None
    actual = [{key: row[key] for key in fields} for row in results]
    # One line for each game, so a diff shows which ones changed.
    lines = ",\n".join(json.dumps(row) for row in actual)
    (output / ACTUAL_PANEL).write_bytes(f"[\n{lines}\n]\n".encode())
    return [
        {"seed": now["seed"], "expected": before, "actual": now}
        for before, now in zip(expected, actual, strict=True)
        if before != now
    ]


def run_panel(
    seeds=None,
    cap=None,
    *,
    output: Path,
    profile_id: str | None = None,
    panel: str = "fixed",
):
    """Play each game of a panel twice and compare the whole panel with its values.

    Other seeds, another cap or another profile still use the policies of the panel,
    but the run is not compared.
    """
    chosen = PANELS[panel]
    seeds = chosen.seeds if seeds is None else seeds
    cap = chosen.cap if cap is None else cap
    profile_id = chosen.profile_id if profile_id is None else profile_id
    game_profile = get_profile(profile_id)
    output.mkdir(parents=True, exist_ok=True)
    profile = {
        "revision": _revision(),
        "python": platform.python_version(),
        "seats": list(game_profile.seats),
        "policy": chosen.policy_name,
        "profile": game_profile.profile_id,
        "starting_cents": game_profile.starting_cents,
        "conservation": True,
        "seeds": list(seeds),
        "cap": cap,
        "decks": {
            "loot": [asdict(ref) for ref in game_profile.deck("loot")],
            "treasure": [asdict(ref) for ref in game_profile.deck("treasure")],
            "monster": [asdict(ref) for ref in game_profile.deck("monster")],
        },
    }
    expected = _expected_panel(chosen, profile)  # a missing file stops the run at once
    results, divergences = [], []
    for seed in profile["seeds"]:
        first, second = (
            run_seed(seed, cap, profile_id, chosen.policies(game_profile.seats, seed))
            for _ in range(2)
        )
        divergence = first_divergence(first, second)
        row = first.summary
        results.append(row)
        if divergence is not None:
            divergences.append({"seed": seed, **divergence})
        if row["outcome"] != "win" or divergence is not None:
            (output / f"seed-{seed}.json").write_text(
                _json(
                    {
                        "profile": profile,
                        "first": asdict(first),
                        "second": asdict(second),
                        "divergence": divergence,
                    }
                ),
                encoding="utf-8",
            )
        # Compact CI evidence: full board details remain in the uploaded report.
        compact = {key: val for key, val in row.items() if key != "final"}
        if row["final"] is not None:
            compact["board"] = row["final"]["board"]
            compact["deck_sizes"] = row["final"]["deck_sizes"]
            compact["souls"] = [len(p["souls"]) for p in row["final"]["players"]]
            compact["covered"] = row["final"]["covered"]
            compact["priority"] = row["final"]["priority"]
            compact["stack"] = row["final"]["stack"]
        print("DEMO_SEED " + _json(compact), flush=True)
    outcomes = Counter(row["outcome"] for row in results)
    totals = {
        "wins": outcomes["win"],
        "ties": outcomes["tie"],
        "caps": outcomes["cap"],
        "errors": outcomes["error"],
        "commands": sum(r["commands"] for r in results),
    }
    changes = _panel_changes(expected, results, output, chosen.fields)
    report = {
        "profile": profile,
        "totals": totals,
        "results": results,
        "divergences": divergences,
        "panel_changes": changes,
    }
    (output / "report.json").write_text(_json(report), encoding="utf-8")
    print(
        "DEMO_TOTALS "
        + _json({**totals, "divergences": len(divergences), "panel_changes": changes}),
        flush=True,
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seed", type=int, action="append", help="repeat for multiple seeds"
    )
    parser.add_argument("--cap", type=int)
    parser.add_argument("--output", type=Path, default=Path("diagnostic-report"))
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument(
        "--panel",
        choices=PANELS,
        default="fixed",
        help="the panel that gives the bots, and the seeds, cap and profile not given",
    )
    args = parser.parse_args()
    report = run_panel(
        args.seed,
        args.cap,
        output=args.output,
        profile_id=args.profile,
        panel=args.panel,
    )
    blocked = any(
        r["cap_reason"] == "unexplained_no_combat_progress" for r in report["results"]
    )
    changes = report["panel_changes"]
    if changes:
        panel = PANELS[args.panel]
        print(
            f"PANEL_CHANGED first at seed {changes[0]['seed']}, "
            f"{len(changes)} of {len(panel.seeds)} games. If this is intended, replace "
            f"{panel.expected} with {args.output / ACTUAL_PANEL} "
            "and explain the change in the same PR."
        )
    failed = report["totals"]["errors"] or report["divergences"] or blocked or changes
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
