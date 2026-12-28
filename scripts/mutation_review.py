"""Run focused mutation scenarios on isolated copies of the gameplay sources.

Each defect gets its own copy, so the checked-out sources are never edited.
Only a failed test counts as a detection. A timeout, a collection error or a
broken fixture is reported as such and makes the review fail. A test that fails
because of the environment still looks like a detection, so read its name.
"""

import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "mutations"
TIMEOUT_SECONDS = 90
WORKERS = max(1, min(8, (os.cpu_count() or 2) // 2))
COMBAT = "foursouls/rulesets/common/combat.py"
TESTS = (
    "tests/acceptance/test_dice_on_stack.py",
    "tests/acceptance/test_player_decisions.py",
    "tests/acceptance/test_pile_operations.py",
    "tests/acceptance/test_r16_cancellation.py",
    "tests/acceptance/test_universal_roll_listeners.py",
    "tests/acceptance/test_viewer_cli.py",
    "tests/acceptance/test_v2_demo_pack.py",
    "tests/unit/test_continuation.py",
    "tests/unit/test_kill_rewards.py",
    "tests/unit/test_conservation.py",
    "tests/unit/test_game_pass_window.py",
)
MUTATIONS = {
    "reverse_hit": (
        COMBAT,
        "is_hit = roll >= required_roll",
        "is_hit = roll < required_roll",
    ),
    "expose_private_draw": (
        "foursouls/engine/observation.py",
        'event.player_id == viewer or event.source == "monster_kill_treasure"',
        "True",
    ),
    "skip_meaningful_priority": (
        "foursouls/engine/game_loop.py",
        "if self.legal_commands(actor=actor) != [command]:",
        "if command not in self.legal_commands(actor=actor):",
    ),
    "expose_private_pile": (
        "foursouls/engine/observation.py",
        "if event.viewer is None or event.viewer == viewer:",
        "if True:",
    ),
    "collapse_physical_copies": (
        "foursouls/cli/menus.py",
        "for index, card in enumerate(cards, 1)",
        "for index, card in enumerate(cards[:1], 1)",
    ),
    "skip_live_target_check": (
        "foursouls/engine/ability_engine.py",
        "            if _decision_target_is_live(target, game, resolver, decision.kind)\n",
        "",
    ),
    # Every kill pays one cent more than the logged CoinsGained amount.
    "wrong_reward": (
        COMBAT,
        "        _grant_loot_reward(game, frame)\n\n    rolled =",
        "        game.state.get_player(frame.recipient_id).cents += 1\n"
        "        _grant_loot_reward(game, frame)\n\n    rolled =",
    ),
    "skip_actor_check": (
        "foursouls/engine/game_loop.py",
        "actor is not None and actor != self.acting_seat\n        ):",
        "False\n        ):",
    ),
    "repeat_child_result": (
        "foursouls/engine/continuation.py",
        "not isinstance(parent.waiting, WaitForChild)\n"
        "            or parent.waiting.stack_id != child_id\n"
        "            or child is None",
        "child is None",
    ),
    "lose_dead_monster": (
        COMBAT,
        'zones.move_held(dead_monster.card_ref.instance_id, "discard", game.rng)',
        "zones.holding.pop(dead_monster.card_ref.instance_id)",
    ),
    "duplicate_final_roll": (
        "foursouls/engine/dice.py",
        "            if self.combat is not None:\n",
        "            game.emit(RollFinalized(stack_id, roll.roller, roll.controller, "
        "roll.category, roll.final_value, cause_stack_id=roll.cause_stack_id, "
        "source_ref=frame.metadata.source_ref))\n"
        "            if self.combat is not None:\n",
    ),
    "observe_initial_roll": (
        "foursouls/engine/dice.py",
        "                    roll.final_value,\n",
        "                    roll.initial_value,\n",
    ),
    "observe_active_seat_as_roller": (
        "foursouls/model/abilities.py",
        "            triggering_player = event.roller",
        "            triggering_player = active_player_id",
    ),
    "duplicate_listener_subscription": (
        "foursouls/engine/event_dispatcher.py",
        "        subscriptions.append(subscription)",
        "        subscriptions.extend((subscription, subscription))",
    ),
    "keep_covered_subscriptions": (
        COMBAT,
        "    if previous is not None:\n        unregister_monster_abilities",
        "    if previous is not None and not cover:\n        unregister_monster_abilities",
    ),
    # Cursed Gaper. Daddy Long Legs has the same selector after another roll.
    "bind_group_at_placement": (
        "foursouls/data/monsters.yaml",
        "- {type: roll_equals, value: 4}\n      targets:\n"
        "        - {type: all_monsters, stage: resolution}",
        "- {type: roll_equals, value: 4}\n      targets:\n"
        "        - {type: all_monsters, stage: pre_stack}",
    ),
    "expire_modifiers_with_source": (
        "foursouls/engine/duration.py",
        "return self._expire(lambda item: item.zone_entry_id == zone_entry_id)",
        "return self._expire(lambda item: item.zone_entry_id == zone_entry_id "
        "or (item.source is not None and item.source.zone_entry_id == zone_entry_id))",
    ),
    "retain_modifiers_on_zone_exit": (
        "foursouls/engine/game_loop.py",
        "        self.durations.expire_zone_entry(zone_entry_id)\n",
        "",
    ),
    "omit_end_of_turn_expiration": (
        "foursouls/rulesets/common/turn.py",
        "    game.durations.expire_end_of_turn(old_turn_number)\n",
        "",
    ),
    "ignore_printed_cancellation_scope": (
        "foursouls/model/stack_metadata.py",
        "if self is CancellationScope.ANY_ABILITY_OR_LOOT:",
        "if True:",
    ),
    "allow_no_to_cancel_loot": (
        "foursouls/model/stack_metadata.py",
        "return self is CancellationScope.ITEM_ACTIVATION_OR_LOOT",
        "return True",
    ),
    "allow_bean_to_cancel_rolls": (
        "foursouls/model/stack_metadata.py",
        "        if metadata.kind is StackKind.LOOT_PLAY:",
        "        if metadata.kind is StackKind.DIE_ROLL:\n"
        "            return self is CancellationScope.ITEM_ACTIVATION_OR_LOOT\n"
        "        if metadata.kind is StackKind.LOOT_PLAY:",
    ),
    "skip_cents_commitment": (
        "foursouls/engine/cost_engine.py",
        "player.cents -= cost.amount",
        "player.cents -= 0",
    ),
    "discard_cancelled_loot_twice": (
        "foursouls/rulesets/common/effects.py",
        "            item.effect.discard()\n        elif item.metadata.kind",
        "            item.effect.discard()\n            item.effect.discard()\n"
        "        elif item.metadata.kind",
    ),
    "leave_cancelled_sequence_pending": (
        "foursouls/engine/stack.py",
        "return self.remove(stack_id)",
        "return next(item for item in self._items if item.stack_id == stack_id)",
    ),
    "skip_stale_cancellation_validation": (
        "foursouls/rulesets/common/effects.py",
        "return self.stack.can_cancel(self.target_stack_id, self.scope)",
        "return True",
    ),
}


def broken_targets():
    """Return each mutation whose original text is not in its file exactly once."""
    counts = {
        name: (ROOT / filename).read_text(encoding="utf-8").count(original)
        for name, (filename, original, _) in MUTATIONS.items()
    }
    return {name: count for name, count in counts.items() if count != 1}


def mutate(workspace, name):
    filename, original, mutated = MUTATIONS[name]
    path = workspace / filename
    replacement = path.read_text(encoding="utf-8").replace(original, mutated)
    if path.suffix == ".py":
        compile(replacement, filename, "exec")
    path.write_text(replacement, encoding="utf-8")


def classify(code, output):
    """Name the outcome of one pytest run and the test that failed in it."""
    if code == 0:
        return "survived", None
    if code != 1:
        return f"error (exit {code})", None
    # Pytest also exits with 1 when only fixtures break, as with an unwritable
    # temporary folder. Its summary calls those cases ERROR, not FAILED.
    for line in output.splitlines():
        if line.startswith("FAILED "):
            return "killed", line.removeprefix("FAILED ").split(" - ")[0]
    return "error (no failed test)", None


def run_scenario(directory, name):
    workspace = directory / name
    for folder in ("foursouls", "agents", "tests"):
        shutil.copytree(
            ROOT / folder,
            workspace / folder,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    shutil.copyfile(ROOT / "pyproject.toml", workspace / "pyproject.toml")
    if name in MUTATIONS:
        mutate(workspace, name)
    # Stop at the first failure: it proves the detection, and some defects make a
    # later test loop forever.
    command = [sys.executable, "-B", "-m", "pytest", "-x", "-p", "no:cacheprovider"]
    command += ["--color=no", f"--basetemp={workspace / 'tmp'}", *TESTS]
    path = REPORT / f"{name}.log"
    with path.open("wb") as log:
        try:
            result = subprocess.run(
                command,
                cwd=workspace,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return f"timeout ({TIMEOUT_SECONDS} s)", None
    return classify(
        result.returncode, path.read_text(encoding="utf-8", errors="replace")
    )


def main():
    REPORT.mkdir(parents=True, exist_ok=True)
    # A review that stops early must not leave the previous result behind.
    (REPORT / "outcomes.json").unlink(missing_ok=True)
    broken = broken_targets()
    if broken:
        lines = [f"  {name}: {count} matches" for name, count in broken.items()]
        raise SystemExit("\n".join(["Refresh these mutation targets:", *lines]))
    outcomes = {}
    with TemporaryDirectory(dir=REPORT, ignore_cleanup_errors=True) as temporary:
        directory = Path(temporary)
        if run_scenario(directory, "clean")[0] != "survived":
            raise SystemExit("Clean control failed")
        with ThreadPoolExecutor(WORKERS) as pool:
            runs = {
                name: pool.submit(run_scenario, directory, name) for name in MUTATIONS
            }
            for name, run in runs.items():
                outcome, failed = run.result()
                outcomes[name] = {"outcome": outcome, "failed_test": failed}
                print(f"{name}: {outcome} {failed or ''}".rstrip(), flush=True)
        # An environment that broke during the review would look like detections.
        if run_scenario(directory, "clean_after")[0] != "survived":
            raise SystemExit("Clean control failed after the mutations")
    (REPORT / "outcomes.json").write_text(
        json.dumps(outcomes, indent=2) + "\n", encoding="utf-8"
    )
    if any(entry["outcome"] != "killed" for entry in outcomes.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
