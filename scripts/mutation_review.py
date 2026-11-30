"""Run focused mutation scenarios on an isolated copy of the gameplay sources."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "mutations"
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
    "reverse_hit": (COMBAT, "roll >= effective_evade", "roll < effective_evade"),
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
        "isinstance(event, ev.PileObserved) and event.viewer in (None, viewer)",
        "isinstance(event, ev.PileObserved)",
    ),
    "collapse_physical_copies": (
        "foursouls/cli/menus.py",
        "            for card in cards\n        ),",
        "            for card in cards[:1]\n        ),",
    ),
    "skip_live_target_check": (
        "foursouls/engine/ability_engine.py",
        "            if _decision_target_is_live(target, game, resolver)\n",
        "",
    ),
    "wrong_reward": (
        COMBAT,
        "attacker.cents += dead_monster.reward_coin",
        "attacker.cents += dead_monster.reward_coin + 1",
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
        "game.zones.monster_discard.add(dead_monster.card_ref)",
        "pass",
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
    "bind_group_at_placement": (
        "foursouls/data/monsters.yaml",
        "{type: all_monsters, stage: resolution}",
        "{type: all_monsters, stage: pre_stack}",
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


def test_scenario(workspace, name):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", *TESTS],
        cwd=workspace,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=90,
        check=False,
    )
    (REPORT / f"{name}.log").write_bytes(result.stdout)
    return result.returncode


def main():
    REPORT.mkdir(parents=True, exist_ok=True)
    outcomes = {}
    with TemporaryDirectory(dir=REPORT) as directory:
        workspace = Path(directory)
        for folder in ("foursouls", "agents", "tests"):
            shutil.copytree(
                ROOT / folder,
                workspace / folder,
                ignore=shutil.ignore_patterns("__pycache__"),
            )
        shutil.copyfile(ROOT / "pyproject.toml", workspace / "pyproject.toml")
        if test_scenario(workspace, "clean") != 0:
            raise SystemExit("Clean control failed")
        for name, (filename, original, mutated) in MUTATIONS.items():
            path = workspace / filename
            source = path.read_text(encoding="utf-8")
            if source.count(original) != 1:
                raise SystemExit(f"Refresh the {name} mutation for {filename}")
            try:
                replacement = source.replace(original, mutated)
                if path.suffix == ".py":
                    compile(replacement, filename, "exec")
                path.write_text(replacement, encoding="utf-8")
                code = test_scenario(workspace, name)
            finally:
                path.write_text(source, encoding="utf-8")
            outcomes[name] = {0: "survived", 1: "killed"}.get(code, f"error ({code})")
            print(f"{name}: {outcomes[name]}", flush=True)
    (REPORT / "outcomes.json").write_text(
        json.dumps(outcomes, indent=2) + "\n", encoding="utf-8"
    )
    if any(value != "killed" for value in outcomes.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
