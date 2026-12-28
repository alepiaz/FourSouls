from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.model.effects import Effect
    from foursouls.model.target import AnyTarget
    from foursouls.rulesets.common.effects import AoDamageEffect


# ── Tap effect factories ──────────────────────────────────────────────────────
# Each factory returns: make_tap_effect(target, game) -> Effect. aoe_damage returns
# an InteractiveInstruction instead, which only a printed sequence can run.


def _make_aoe_damage(amount):
    def make_tap_effect(target: AnyTarget, game: Game) -> AoDamageEffect:
        from foursouls.rulesets.common.effects import AoDamageEffect

        return AoDamageEffect(amount=amount, game=game)

    return make_tap_effect


def _make_prevent_damage_to_target(amount, entire_instance=False):
    def make_tap_effect(target: "AnyTarget", game: "Game") -> "Effect":
        from foursouls.model.target import MonsterTarget, PlayerTarget
        from foursouls.rulesets.common.effects import (
            PreventDamageEffect,
            PreventDamageToMonsterEffect,
        )

        if isinstance(target, PlayerTarget):
            return PreventDamageEffect(
                player_id=target.player_id,
                amount=amount,
                game=game,
                entire_instance=entire_instance,
            )
        if not isinstance(target, MonsterTarget):
            raise ValueError("damage prevention requires a player or monster")
        return PreventDamageToMonsterEffect(
            slot_index=target.slot_index,
            amount=amount,
            monster_slots=game.zones.monster_slots,
            target=target,
            game=game,
            entire_instance=entire_instance,
        )

    return make_tap_effect


def _make_control_roll(operation, options=(), category=None):
    from foursouls.model.rolls import RollCategory, RollOperation

    op = RollOperation(operation)
    allowed = tuple(options)
    roll_category = RollCategory(category) if category is not None else None
    if op in (RollOperation.ADD, RollOperation.SET):
        if not allowed or any(type(option) is not int for option in allowed):
            raise ValueError("roll value options must be integers")
        if op is RollOperation.SET and any(not 1 <= option <= 6 for option in allowed):
            raise ValueError("set options must be D6 faces")
    elif allowed:
        raise ValueError("reroll and flip do not take value options")

    def make_tap_effect(target, game):
        from foursouls.engine.dice import RollControl

        return RollControl((), target, op, allowed, roll_category)

    return make_tap_effect


def _make_printed_sequence(instructions):
    from pydantic import TypeAdapter

    from foursouls.engine.printed_sequence import PrintedSequence, ResolutionChoice
    from foursouls.model.abilities import ChosenPlayerSelector, EffectDefinition
    from foursouls.model.decisions import BindingStage

    parsed = TypeAdapter(
        tuple[EffectDefinition | ChosenPlayerSelector, ...]
    ).validate_python(instructions)
    if any(
        isinstance(step, ChosenPlayerSelector)
        and step.stage is not BindingStage.RESOLUTION
        for step in parsed
    ):
        raise ValueError("a choice among the instructions is made on resolution")
    definitions = tuple(
        ResolutionChoice(step) if isinstance(step, ChosenPlayerSelector) else step
        for step in parsed
    )
    if not definitions:
        raise ValueError("an activation must have at least one instruction")

    def make_tap_effect(target, game):
        return PrintedSequence(definitions)

    return make_tap_effect


TAP_EFFECT_REGISTRY = {
    "printed_sequence": _make_printed_sequence,
    "aoe_damage": _make_aoe_damage,
    "prevent_damage_to_target": _make_prevent_damage_to_target,
    "control_roll": _make_control_roll,
}


# ── Lifecycle hook factories ──────────────────────────────────────────────────
# on_enters_play(game, player_id) -> None


def _make_set_damage_cap(amount):
    def on_enters_play(game: "Game", player_id: object) -> None:
        game.state.get_player(player_id).damage_cap = amount  # type: ignore[arg-type]

    return on_enters_play


def _make_increase_attack_bonus(amount):
    def on_enters_play(game: "Game", player_id: object) -> None:
        game.state.get_player(player_id).attack_bonus += amount  # type: ignore[arg-type]

    return on_enters_play


LIFECYCLE_REGISTRY = {
    "set_damage_cap": _make_set_damage_cap,
    "increase_attack_bonus": _make_increase_attack_bonus,
}


# ── Public builders ───────────────────────────────────────────────────────────


def build_tap_effect(config: dict):
    """Build a tap-effect factory from a validated YAML config dict."""
    cfg = dict(config)
    effect_type = cfg.pop("type")
    return TAP_EFFECT_REGISTRY[effect_type](**cfg)


def build_lifecycle_hook(hook_name: str, config: dict):
    """Build a lifecycle hook callable from a validated YAML config dict."""
    cfg = dict(config)
    hook_type = cfg.pop("type")
    return LIFECYCLE_REGISTRY[hook_type](**cfg)
