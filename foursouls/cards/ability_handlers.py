from __future__ import annotations

from typing import TYPE_CHECKING

from foursouls.model.stack_metadata import StackKind, StackMetadata

if TYPE_CHECKING:
    from foursouls.engine.dice import RollBranches
    from foursouls.engine.game_loop import Game
    from foursouls.engine.printed_sequence import InteractiveInstruction
    from foursouls.model.effects import Effect


def _resolve_inline_effect(
    cfg: dict, game: Game, origin: StackMetadata
) -> Effect | InteractiveInstruction:
    from foursouls.engine.pile_operations import PileInstruction
    from foursouls.model.abilities import PileOperationEffect
    from foursouls.rulesets.common.effects import (
        DealDamageEffect,
        DrawLoot1Effect,
        GainCentsEffect,
        QueueAbilityDamageEffect,
        ResetAttackEffect,
    )

    if cfg["type"] == "pile_operation":
        return PileInstruction(PileOperationEffect.model_validate(cfg), game)
    cfg = dict(cfg)
    effect_type = cfg.pop("type")
    active_id = game.state.active_player_id
    if effect_type == "deal_damage":
        return QueueAbilityDamageEffect(
            game,
            active_id,
            StackMetadata(
                StackKind.ABILITY_DAMAGE,
                origin.source_kind,
                origin.source_ref,
                zone_entry_id=origin.zone_entry_id,
            ),
            DealDamageEffect(
                player_id=active_id, game=game, origin_ref=origin.source_ref, **cfg
            ),
        )
    if effect_type == "gain_cents":
        return GainCentsEffect(player_id=active_id, log=game.log, game=game, **cfg)
    if effect_type == "draw_loot":
        if game.zones is None:
            raise RuntimeError("Loot draw requires game zones")
        return DrawLoot1Effect(
            player_id=active_id,
            loot_deck=game.zones.draw_source("loot", game.rng),
            log=game.log,
            game=game,
            count=cfg.get("count", 1),
        )
    if effect_type == "reset_attack":
        return ResetAttackEffect()
    raise ValueError(f"Unknown inline effect type: {effect_type!r}")


def _make_roll_branches(branches: dict):
    def event_effect(game: Game, origin: StackMetadata) -> RollBranches:
        from foursouls.engine.dice import RollBranches

        resolved = {
            roll_val: _resolve_inline_effect(branch_cfg, game, origin)
            for roll_val, branch_cfg in branches.items()
        }
        return RollBranches((), resolved)

    return event_effect


def _make_reset_attack():
    def event_effect(_game: Game, _origin: StackMetadata) -> Effect:
        from foursouls.rulesets.common.effects import ResetAttackEffect

        return ResetAttackEffect()

    return event_effect


EVENT_EFFECT_REGISTRY = {
    "roll_branches": _make_roll_branches,
    "reset_attack": _make_reset_attack,
}


def build_event_effect(config: dict):
    """Build an event-card effect factory from validated YAML."""
    cfg = dict(config)
    effect_type = cfg.pop("type")
    factory = EVENT_EFFECT_REGISTRY[effect_type]
    return factory(**cfg)
