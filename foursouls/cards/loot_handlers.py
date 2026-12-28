from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from foursouls.model.effects import Effect
    from foursouls.model.rolls import RollOperation


# ── Loot effect factories ─────────────────────────────────────────────────────
#
# Each factory accepts YAML parameters and returns a callable:
#   make_effect(controller_id, *, target, monster_slots, rng, loot_deck, log, stack) -> Effect
#
# Unused kwargs are absorbed with **_ so callers can always pass the full
# context bag without knowing which keys each card needs.


def _make_gain_cents(amount):
    def make_effect(controller_id, *, target=None, log=None, game=None, **_) -> Effect:
        from foursouls.rulesets.common.effects import GainCentsEffect

        return GainCentsEffect(
            player_id=controller_id, amount=amount, log=log, game=game
        )

    return make_effect


def _make_deal_damage_to_target(amount):
    def make_effect(
        controller_id,
        *,
        target,
        monster_slots=None,
        game=None,
        source_card_ref=None,
        **_,
    ) -> Effect:
        from foursouls.model.target import PlayerTarget
        from foursouls.rulesets.common.effects import (
            DealDamageEffect,
            DealDamageToMonsterEffect,
            QueueAbilityDamageEffect,
        )

        if isinstance(target, PlayerTarget):
            damage = DealDamageEffect(
                player_id=target.player_id,
                amount=amount,
                game=game,
                controller_id=controller_id,
                source_card_ref=source_card_ref,
            )
        else:
            damage = DealDamageToMonsterEffect(
                slot_index=target.slot_index,
                amount=amount,
                monster_slots=monster_slots,
                target=target,
                game=game,
                controller_id=controller_id,
                source_card_ref=source_card_ref,
            )
        if game is None or source_card_ref is None:
            return damage
        return QueueAbilityDamageEffect(
            game,
            controller_id,
            _loot_damage_metadata(source_card_ref),
            damage,
            label="LootDamage",
        )

    return make_effect


def _make_prevent_damage_to_target(amount, single_instance=False):
    def make_effect(
        controller_id, *, target, monster_slots=None, game=None, **_
    ) -> Effect:
        from foursouls.model.target import PlayerTarget
        from foursouls.rulesets.common.effects import (
            PreventDamageEffect,
            PreventDamageToMonsterEffect,
        )

        if isinstance(target, PlayerTarget):
            return PreventDamageEffect(
                player_id=target.player_id,
                amount=amount,
                game=game,
                single_instance=single_instance,
            )
        return PreventDamageToMonsterEffect(
            slot_index=target.slot_index,
            amount=amount,
            monster_slots=monster_slots,
            target=target,
            game=game,
            single_instance=single_instance,
        )

    return make_effect


def _make_cancel_stack_item():
    def make_effect(
        controller_id, *, target, stack, cancellation_scope, log=None, **_
    ) -> Effect:
        from foursouls.rulesets.common.effects import build_cancellation_effect

        return build_cancellation_effect(target, stack, log, cancellation_scope)

    return make_effect


def _loot_damage_metadata(source_card_ref):
    from foursouls.model.stack_metadata import (
        StackKind,
        StackMetadata,
        StackSourceKind,
    )

    return StackMetadata(
        StackKind.ABILITY_DAMAGE, StackSourceKind.LOOT, source_card_ref
    )


def _resolve_inline_loot_effect(
    cfg: dict,
    *,
    controller_id,
    loot_deck=None,
    log=None,
    game=None,
    source_card_ref=None,
    **_,
) -> Effect:
    cfg = dict(cfg)
    effect_type = cfg.pop("type")
    from foursouls.rulesets.common.effects import (
        AllPlayersDrawLootEffect,
        AllPlayersGainCentsEffect,
        AllPlayersTakeDamageEffect,
    )

    if effect_type == "all_gain_cents":
        return AllPlayersGainCentsEffect(
            log=log, game=game, controller_id=controller_id, **cfg
        )
    if effect_type == "all_draw_loot":
        if loot_deck is None:
            raise ValueError("All-player loot draw requires a draw source")
        return AllPlayersDrawLootEffect(
            loot_deck=loot_deck, log=log, game=game, controller_id=controller_id, **cfg
        )
    if effect_type == "all_take_damage":
        if game is None or source_card_ref is None:
            raise ValueError("All-player loot damage requires a game and a source card")
        return AllPlayersTakeDamageEffect(
            game=game,
            controller_id=controller_id,
            metadata=_loot_damage_metadata(source_card_ref),
            label="LootDamage",
            **cfg,
        )
    raise ValueError(f"Unknown inline loot effect type: {effect_type!r}")


def _make_roll_branches(branches: dict):
    def make_effect(
        controller_id,
        *,
        rng,
        loot_deck=None,
        log=None,
        game=None,
        source_card_ref=None,
        **_,
    ) -> Effect:
        from foursouls.engine.dice import RollBranches

        resolved = {
            roll_val: _resolve_inline_loot_effect(
                branch_cfg,
                controller_id=controller_id,
                loot_deck=loot_deck,
                log=log,
                game=game,
                source_card_ref=source_card_ref,
            )
            for roll_val, branch_cfg in branches.items()
        }
        return RollBranches((), resolved)

    return make_effect


def _make_roll_control(operation: RollOperation, *, options: tuple[int, ...] = ()):
    def make_effect(controller_id, *, target, **_):
        from foursouls.engine.dice import RollControl

        return RollControl((), target, operation, options)

    return make_effect


def _make_pile_operation(**config):
    from foursouls.engine.printed_sequence import PrintedSequence
    from foursouls.model.abilities import PileOperationEffect

    sequence = PrintedSequence((PileOperationEffect.model_validate(config),))

    def make_effect(controller_id, **_) -> PrintedSequence:
        return sequence

    return make_effect


def _make_reroll():
    from foursouls.model.rolls import RollOperation

    return _make_roll_control(RollOperation.REROLL)


def _make_set_roll(options: list[int]):
    from foursouls.model.rolls import RollOperation

    if not options or any(
        type(face) is not int or not 1 <= face <= 6 for face in options
    ):
        raise ValueError("roll face choices must be integers from 1 to 6")
    if len(set(options)) != len(options):
        raise ValueError("roll face choices must be unique")
    return _make_roll_control(RollOperation.SET, options=tuple(options))


LOOT_EFFECT_REGISTRY = {
    "gain_cents": _make_gain_cents,
    "deal_damage_to_target": _make_deal_damage_to_target,
    "prevent_damage_to_target": _make_prevent_damage_to_target,
    "cancel_stack_item": _make_cancel_stack_item,
    "roll_branches": _make_roll_branches,
    "pile_operation": _make_pile_operation,
    "reroll": _make_reroll,
    "set_roll": _make_set_roll,
}


def build_loot_effect(config: dict):
    """Build a loot effect factory from a validated YAML config dict."""
    cfg = dict(config)
    effect_type = cfg.pop("type")
    factory = LOOT_EFFECT_REGISTRY[effect_type]
    return factory(**cfg)
