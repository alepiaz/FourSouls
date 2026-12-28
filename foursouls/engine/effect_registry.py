from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, TypeVar

from foursouls.engine.events import MonsterDied
from foursouls.model.abilities import (
    AbilityContext,
    AssignCurseDefinition,
    ChangeCentsDefinition,
    DamageEachPlayerDefinition,
    DiscardCurseDefinition,
    DoubleMonsterRewardsEffect,
    DrawControllerLootDefinition,
    EffectDefinition,
    ForceEndTurnDefinition,
    GrantAttackDefinition,
    ModifyEventAmountEffect,
    MovePileTopDefinition,
    PayHpDefinition,
    PreventDamageDefinition,
    PreventDamageOnRollEffect,
    PreventEventEffect,
    ScheduleTurnDefinition,
    SwapSourceItemDefinition,
    TransferItemDefinition,
)
from foursouls.model.abilities import (
    DealDamageEffect as DealDamageDefinition,
)
from foursouls.model.abilities import (
    DestroyItemEffect as DestroyItemDefinition,
)
from foursouls.model.abilities import (
    DestroySoulEffect as DestroySoulDefinition,
)
from foursouls.model.abilities import (
    DestroySourceEffect as DestroySourceDefinition,
)
from foursouls.model.abilities import ExpandSlotsEffect as ExpandSlotsDefinition
from foursouls.model.abilities import (
    ForceAttackEffect as ForceAttackDefinition,
)
from foursouls.model.abilities import (
    GrantDeckAttackEffect as GrantDeckAttackDefinition,
)
from foursouls.model.abilities import (
    HealEffect as HealDefinition,
)
from foursouls.model.abilities import (
    HealSourceEffect as HealSourceDefinition,
)
from foursouls.model.abilities import KillPlayerEffect as KillPlayerDefinition
from foursouls.model.abilities import (
    ModifyMonsterGroupStatsEffect as ModifyMonsterGroupStatsDefinition,
)
from foursouls.model.abilities import (
    ModifySourceStatsEffect as ModifySourceStatsDefinition,
)
from foursouls.model.abilities import MoveCardEffect as MoveCardDefinition
from foursouls.model.effects import Effect
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.stack_metadata import StackKind, StackMetadata, StackSourceKind
from foursouls.model.target import (
    ItemTarget,
    MonsterTarget,
    PileTarget,
    PlayerTarget,
    SoulTarget,
)
from foursouls.rulesets.common.curses import CurseMovement
from foursouls.rulesets.common.effects import (
    AllPlayersTakeDamageEffect,
    DealDamageEffect,
    DestroyItemEffect,
    DestroyMonsterEffect,
    DestroySoulEffect,
    ForceAttackEffect,
    ForceEndTurnEffect,
    GainCentsEffect,
    GrantDeckAttackEffect,
    HealEffect,
    HealMonsterEffect,
    KillPlayerEffect,
    LoseCentsEffect,
    ModifyMonsterGroupStatsEffect,
    ModifyMonsterStatsEffect,
    PayHpEffect,
    PreventDamageEffect,
    QueueAbilityDamageEffect,
    ResetAttackEffect,
    ScheduleTurnEffect,
)
from foursouls.rulesets.common.movement import (
    MoveCardEffect,
    MovePileTopEffect,
    TransferItemEffect,
)
from foursouls.rulesets.common.resources import Destruction
from foursouls.rulesets.common.shop import ExpandSlotsEffect

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game


class EffectBuildError(ValueError):
    pass


EffectBuilder = Callable[[object, AbilityContext, "Game"], Effect]


class EffectRegistry:
    def __init__(self) -> None:
        self._builders: dict[type[object], EffectBuilder] = {}
        self.register(GrantDeckAttackDefinition, self._build_grant_deck_attack)
        self.register(GrantAttackDefinition, self._build_grant_attack)
        self.register(DealDamageDefinition, self._build_deal_damage)
        self.register(DamageEachPlayerDefinition, self._build_damage_each_player)
        self.register(ForceEndTurnDefinition, self._build_force_end_turn)
        self.register(ScheduleTurnDefinition, self._build_schedule_turn)
        self.register(HealDefinition, self._build_heal)
        self.register(ChangeCentsDefinition, self._build_change_cents)
        self.register(PayHpDefinition, self._build_pay_hp)
        self.register(PreventDamageDefinition, self._build_prevent_damage)
        self.register(KillPlayerDefinition, self._build_kill_player)
        self.register(DoubleMonsterRewardsEffect, self._build_double_monster_rewards)
        self.register(HealSourceDefinition, self._build_heal_source)
        self.register(DestroyItemDefinition, self._build_destroy_item)
        self.register(DrawControllerLootDefinition, self._build_draw_controller_loot)
        self.register(SwapSourceItemDefinition, self._build_swap_source_item)
        self.register(ForceAttackDefinition, self._build_force_attack)
        self.register(DestroySoulDefinition, self._build_destroy_soul)
        self.register(AssignCurseDefinition, self._build_assign_curse)
        self.register(DiscardCurseDefinition, self._build_discard_curse)
        self.register(DestroySourceDefinition, self._build_destroy_source)
        self.register(ModifySourceStatsDefinition, self._build_modify_source_stats)
        self.register(
            ModifyMonsterGroupStatsDefinition, self._build_modify_monster_group_stats
        )
        self.register(ModifyEventAmountEffect, self._replacement_only)
        self.register(PreventEventEffect, self._replacement_only)
        self.register(PreventDamageOnRollEffect, self._replacement_only)
        self.register(MoveCardDefinition, self._build_move_card)
        self.register(MovePileTopDefinition, self._build_move_pile_top)
        self.register(TransferItemDefinition, self._build_transfer_item)
        self.register(ExpandSlotsDefinition, self._build_expand_slots)

    @staticmethod
    def _build_force_end_turn(definition, context, game) -> Effect:
        return ForceEndTurnEffect(game)

    @staticmethod
    def _build_schedule_turn(definition, context, game) -> Effect:
        target = _single_target(context, PlayerTarget)
        if not isinstance(target, PlayerTarget):
            raise EffectBuildError("turn scheduling requires a player")
        return ScheduleTurnEffect(target.player_id, skip=definition.type == "skip_turn")

    @staticmethod
    def _build_expand_slots(definition, context, game) -> Effect:
        return ExpandSlotsEffect(game, definition.slots)

    @staticmethod
    def _build_move_card(definition, context, game) -> Effect:
        try:
            target = context.selected_targets[definition.target_index]
        except IndexError as exc:
            raise EffectBuildError("move_card requires a bound target") from exc
        return MoveCardEffect(game, target, definition.destination)

    @staticmethod
    def _build_move_pile_top(_definition, context, game) -> Effect:
        return MovePileTopEffect(game, _single_target(context, PileTarget))

    @staticmethod
    def _build_transfer_item(definition, context, game) -> Effect:
        try:
            item = context.selected_targets[definition.item_target_index]
            destination = context.selected_targets[definition.destination_target_index]
        except IndexError as exc:
            raise EffectBuildError("transfer_item requires two bound targets") from exc
        return TransferItemEffect(game, item, destination)

    def register(
        self,
        definition_type: type[object],
        builder: EffectBuilder,
        *,
        replace: bool = False,
    ) -> None:
        if definition_type in self._builders and not replace:
            raise ValueError(
                f"builder already registered for {definition_type.__name__}"
            )
        self._builders[definition_type] = builder

    def build(
        self,
        definition: EffectDefinition,
        context: AbilityContext,
        game: "Game",
    ) -> Effect:
        builder = self._builders.get(type(definition))
        if builder is None:
            raise EffectBuildError(f"no effect builder for {type(definition).__name__}")
        return builder(definition, context, game)

    def build_sequence(
        self,
        definitions: Iterable[EffectDefinition],
        context: AbilityContext,
        game: "Game",
    ) -> tuple[Effect, ...]:
        return tuple(
            self.build(definition, context, game) for definition in definitions
        )

    @staticmethod
    def _build_grant_attack(_definition, _context, _game) -> Effect:
        return ResetAttackEffect()

    @staticmethod
    def _build_grant_deck_attack(
        definition: object,
        context: AbilityContext,
        game: "Game",
    ) -> Effect:
        if not isinstance(definition, GrantDeckAttackDefinition):
            raise TypeError("invalid grant-deck-attack definition")
        return GrantDeckAttackEffect(required=definition.required)

    @staticmethod
    def _build_deal_damage(
        definition: object,
        context: AbilityContext,
        game: "Game",
    ) -> Effect:
        if not isinstance(definition, DealDamageDefinition):
            raise TypeError("invalid damage definition")
        target = _single_target(context, PlayerTarget)
        damage = DealDamageEffect(
            player_id=target.player_id,
            amount=definition.amount,
            damage_type=definition.damage_type,
            game=game,
            controller_id=context.controller_id,
            source_card_ref=context.source.card_ref,
            source_zone=context.source.zone,
        )
        source = context.source
        source_kind = StackSourceKind.for_zone(source.zone)
        return QueueAbilityDamageEffect(
            game,
            context.controller_id,
            StackMetadata(
                StackKind.ABILITY_DAMAGE,
                source_kind,
                source.card_ref,
                zone_entry_id=source.zone_entry_id,
            ),
            damage,
        )

    @staticmethod
    def _build_damage_each_player(definition, context, game) -> Effect:
        source = context.source
        return AllPlayersTakeDamageEffect(
            definition.amount,
            game,
            context.controller_id,
            StackMetadata(
                StackKind.ABILITY_DAMAGE,
                StackSourceKind.for_zone(source.zone),
                source.card_ref,
                zone_entry_id=source.zone_entry_id,
            ),
            dealer=source,
        )

    @staticmethod
    def _build_heal(
        definition: object,
        context: AbilityContext,
        game: "Game",
    ) -> Effect:
        if not isinstance(definition, HealDefinition):
            raise TypeError("invalid heal definition")
        target = _single_target(context, PlayerTarget)
        return HealEffect(player_id=target.player_id, amount=definition.amount)

    @staticmethod
    def _build_pay_hp(definition, context, game) -> Effect:
        return PayHpEffect(context.controller_id, definition.hp, game)

    @staticmethod
    def _build_prevent_damage(definition, context, game) -> Effect:
        player = _single_target(context, PlayerTarget).player_id
        return PreventDamageEffect(
            player, definition.amount, game, single_instance=True
        )

    @staticmethod
    def _build_change_cents(definition, context, game) -> Effect:
        player = _single_target(context, PlayerTarget).player_id
        if definition.type == "gain_cents":
            return GainCentsEffect(player, definition.amount, game.log, game)
        return LoseCentsEffect(player, definition.amount, game)

    @staticmethod
    def _build_double_monster_rewards(
        definition: object, context: AbilityContext, game: Game
    ) -> Effect:
        from foursouls.rulesets.common.combat import DoubleHeldMonsterRewards

        event = context.triggering_event
        if not isinstance(event, MonsterDied):
            raise EffectBuildError("doubling a monster reward requires a death event")
        return DoubleHeldMonsterRewards(game, event.card_ref)

    @staticmethod
    def _build_kill_player(
        definition: object, context: AbilityContext, game: Game
    ) -> Effect:
        target = _single_target(context, PlayerTarget)
        if not isinstance(target, PlayerTarget):
            raise EffectBuildError("killing a player requires a player target")
        return KillPlayerEffect(target.player_id)

    @staticmethod
    def _build_heal_source(
        definition: object,
        context: AbilityContext,
        game: "Game",
    ) -> Effect:
        if not isinstance(definition, HealSourceDefinition):
            raise TypeError("invalid heal-source definition")
        target, monster = _source_monster(context, game)
        return HealMonsterEffect(
            monster_slots=game.zones.monster_slots,
            slot_index=target.slot_index,
            monster=monster,
            amount=definition.amount,
            target=target,
        )

    @staticmethod
    def _build_draw_controller_loot(definition, context, game) -> Effect:
        from foursouls.rulesets.common.effects import DrawLoot1Effect

        if game.zones is None:
            raise EffectBuildError("game zones are not initialized")
        return DrawLoot1Effect(
            context.controller_id,
            game.zones.draw_source("loot", game.rng),
            log=game.log,
            game=game,
        )

    @staticmethod
    def _build_swap_source_item(definition, context, game) -> Effect:
        from foursouls.rulesets.common.movement import TransferItemEffect

        target = _single_target(context, ItemTarget)
        if not isinstance(context.source_target, ItemTarget):
            raise EffectBuildError("swapping the source requires an item source")
        source = game.zone_identities.resolve_continuous_item(context.source_target)
        current_target = game.zone_identities.resolve_continuous_item(target)
        if (
            current_target is not None
            and current_target.player_id == context.controller_id
        ):
            current_target = None
        return TransferItemEffect(
            game, source, current_target, allow_eternal_source=True
        )

    @staticmethod
    def _build_destroy_item(definition, context, game) -> Effect:
        target = _single_target(context, ItemTarget)
        if game.zones is None:
            raise EffectBuildError("game zones are not initialized")
        operation = DestroyItemEffect(
            target.player_id,
            target.card_ref,
            game.zones.treasure_discard,
            zones=game.zones,
            target=target,
            zone_identities=game.zone_identities,
            on_remove=lambda ref: game.retire_play_card(ref, "item"),
        )
        return Destruction(game, operation.card_ref, operation, operation.player_id)

    @staticmethod
    def _build_force_attack(definition, context, game) -> Effect:
        target = _single_target(context, MonsterTarget)
        if game.zones is None:
            raise EffectBuildError("game zones are not initialized")
        slots = game.zones.monster_slots
        if target.card_ref is not None:
            return ForceAttackEffect(
                target.slot_index, target.card_ref, slots, target=target
            )
        monster = slots.get(target.slot_index)
        if monster is None:
            raise EffectBuildError("forced attack requires an occupied slot")
        return ForceAttackEffect(target.slot_index, monster.card_ref, slots)

    @staticmethod
    def _build_assign_curse(definition, context, game) -> Effect:
        return CurseMovement(
            game,
            context.source,
            _single_target(context, PlayerTarget).player_id,
        )

    @staticmethod
    def _build_discard_curse(definition, context, game) -> Effect:
        return CurseMovement(game, context.source)

    @staticmethod
    def _build_destroy_soul(
        definition: object,
        context: AbilityContext,
        game: "Game",
    ) -> Effect:
        if not isinstance(definition, DestroySoulDefinition):
            raise TypeError("invalid destroy-soul definition")
        target = _single_target(context, SoulTarget)
        if game.zones is None:
            raise EffectBuildError("game zones are not initialized")

        from foursouls.rulesets.common.bonus_souls import retire_removed_bonus_soul

        def discard_soul(ref):
            if retire_removed_bonus_soul(game, ref):
                return
            game.retire_play_card(ref, "soul")
            game.zones.monster_discard.add(ref)

        operation = DestroySoulEffect(
            player_id=target.player_id,
            card_ref=target.card_ref,
            target=target,
            zone_identities=game.zone_identities,
            on_remove=discard_soul,
        )
        return Destruction(game, operation.card_ref, operation, operation.player_id)

    @staticmethod
    def _build_destroy_source(
        definition: object,
        context: AbilityContext,
        game: "Game",
    ) -> Effect:
        if not isinstance(definition, DestroySourceDefinition):
            raise TypeError("invalid destroy-source definition")
        target, monster = _source_monster(context, game)
        operation = DestroyMonsterEffect(
            monster_slots=game.zones.monster_slots,
            slot_index=target.slot_index,
            monster=monster,
            target=target,
        )
        return Destruction(
            game, context.source.card_ref, operation, game.state.active_player_id
        )

    @staticmethod
    def _build_modify_source_stats(
        definition: object,
        context: AbilityContext,
        game: "Game",
    ) -> Effect:
        if not isinstance(definition, ModifySourceStatsDefinition):
            raise TypeError("invalid source-stat definition")
        if definition.duration != "end_of_turn":
            raise EffectBuildError(
                "source stat modifiers currently require end_of_turn duration"
            )
        target, monster = _source_monster(context, game)
        return ModifyMonsterStatsEffect(
            monster_slots=game.zones.monster_slots,
            slot_index=target.slot_index,
            monster=monster,
            attack_delta=definition.attack_delta,
            evade_delta=definition.evade_delta,
            duration_manager=game.durations,
            zone_entry_id=context.source.zone_entry_id,
            expires_turn=game.state.turn_number,
            target=target,
            source=context.source,
            execution_stack_id=context.execution_stack_id,
        )

    @staticmethod
    def _build_modify_monster_group_stats(
        definition: object,
        context: AbilityContext,
        game: Game,
    ) -> Effect:
        if not isinstance(definition, ModifyMonsterGroupStatsDefinition):
            raise TypeError("invalid monster group stat definition")
        if game.zones is None:
            raise EffectBuildError("game zones are not initialized")
        slots = game.zones.monster_slots
        modifiers = []
        for target in context.selected_targets:
            if not isinstance(target, MonsterTarget) or target.zone_entry_id is None:
                raise EffectBuildError("monster group requires bound monster targets")
            modifiers.append(
                ModifyMonsterStatsEffect(
                    monster_slots=slots,
                    slot_index=target.slot_index,
                    monster=slots.get(target.slot_index),
                    attack_delta=definition.attack_delta,
                    evade_delta=definition.evade_delta,
                    duration_manager=game.durations,
                    zone_entry_id=target.zone_entry_id,
                    expires_turn=game.state.turn_number,
                    target=target,
                    source=context.source,
                    execution_stack_id=context.execution_stack_id,
                )
            )
        return ModifyMonsterGroupStatsEffect(tuple(modifiers))

    @staticmethod
    def _replacement_only(
        definition: object,
        context: AbilityContext,
        game: "Game",
    ) -> Effect:
        raise EffectBuildError(
            f"{type(definition).__name__} requires the replacement pipeline"
        )


TargetType = TypeVar("TargetType")


def _single_target(
    context: AbilityContext, target_type: type[TargetType]
) -> TargetType:
    matching = tuple(
        target for target in context.selected_targets if isinstance(target, target_type)
    )
    if len(matching) != 1:
        raise EffectBuildError(
            f"effect requires exactly one {target_type.__name__} target"
        )
    return matching[0]


def _source_monster(
    context: AbilityContext,
    game: "Game",
) -> tuple[MonsterTarget, MonsterInPlay | None]:
    if game.zones is None:
        raise EffectBuildError("game zones are not initialized")
    target = _single_target(context, MonsterTarget)
    monster = game.zones.monster_slots.get(target.slot_index)
    if target.zone_entry_id is not None:
        if (
            target.card_ref != context.source.card_ref
            or target.zone_entry_id != context.source.zone_entry_id
        ):
            raise EffectBuildError(
                "source target does not match the captured incarnation"
            )
    elif monster is None or monster.card_ref != context.source.card_ref:
        raise EffectBuildError("resolved source monster is no longer in that slot")
    return target, monster
