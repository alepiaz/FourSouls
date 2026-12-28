from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from foursouls.engine.events import (
    CharacterActivated,
    CombatRollResult,
    DamageDealt,
    DamageWouldBeDealt,
    Event,
    ItemActivated,
    MonsterDeathWouldOccur,
    MonsterDied,
    RollFinalized,
)
from foursouls.model.decisions import BindingStage, DecisionResult
from foursouls.model.piles import DeckKind, PileDestination, PileKind
from foursouls.model.refs import CardId, CardRef, PlayerId
from foursouls.model.target import AnyTarget


class _StrictDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AbilityKind(StrEnum):
    TRIGGERED = "triggered"
    ACTIVATED = "activated"
    STATIC = "static"
    REPLACEMENT = "replacement"


class EventTriggerDefinition(_StrictDefinition):
    type: Literal["event"] = "event"
    event_type: str = Field(min_length=1)


class AlwaysCondition(_StrictDefinition):
    type: Literal["always"] = "always"


class RollEqualsCondition(_StrictDefinition):
    type: Literal["roll_equals"] = "roll_equals"
    value: int = Field(ge=1, le=6)


class RollInCondition(_StrictDefinition):
    type: Literal["roll_in"] = "roll_in"
    values: tuple[int, ...] = Field(min_length=1)


class PositiveDamageCondition(_StrictDefinition):
    type: Literal["positive_damage"] = "positive_damage"


class CombatDamageCondition(_StrictDefinition):
    """The damage results from an attack roll."""

    type: Literal["combat_damage"] = "combat_damage"


class SourceInZoneCondition(_StrictDefinition):
    type: Literal["source_in_zone"] = "source_in_zone"
    zone: Literal["monster_slot", "item", "character", "loot", "discard"]


class EventSourceIsAbilitySourceCondition(_StrictDefinition):
    type: Literal["event_source_is_ability_source"] = "event_source_is_ability_source"


class EventSourceIsNotAbilitySourceCondition(_StrictDefinition):
    type: Literal["event_source_is_not_ability_source"] = (
        "event_source_is_not_ability_source"
    )


class EventTargetIsAbilitySourceCondition(_StrictDefinition):
    type: Literal["event_target_is_ability_source"] = "event_target_is_ability_source"


class TriggeringPlayerIsControllerCondition(_StrictDefinition):
    type: Literal["triggering_player_is_controller"] = "triggering_player_is_controller"


class ControllerResourceEqualsCondition(_StrictDefinition):
    type: Literal["controller_resource_equals"] = "controller_resource_equals"
    resource: Literal["hand_size", "cents"]
    value: int = Field(ge=0)


class AttackRollOccurrenceCondition(_StrictDefinition):
    type: Literal["attack_roll_occurrence"] = "attack_roll_occurrence"
    every: int | None = Field(default=None, gt=0)


class SourceCounterAtLeastCondition(_StrictDefinition):
    type: Literal["source_counter_at_least"] = "source_counter_at_least"
    counter: str = Field(min_length=1)
    amount: int = Field(gt=0)


ConditionDefinition = Annotated[
    Union[
        AlwaysCondition,
        TriggeringPlayerIsControllerCondition,
        ControllerResourceEqualsCondition,
        AttackRollOccurrenceCondition,
        SourceCounterAtLeastCondition,
        RollEqualsCondition,
        RollInCondition,
        PositiveDamageCondition,
        CombatDamageCondition,
        SourceInZoneCondition,
        EventSourceIsAbilitySourceCondition,
        EventSourceIsNotAbilitySourceCondition,
        EventTargetIsAbilitySourceCondition,
    ],
    Field(discriminator="type"),
]


class SourceSelector(_StrictDefinition):
    type: Literal["source"] = "source"


class ControllerSelector(_StrictDefinition):
    type: Literal["controller"] = "controller"


class ActivePlayerSelector(_StrictDefinition):
    type: Literal["active_player"] = "active_player"


class TriggerTargetSelector(_StrictDefinition):
    type: Literal["trigger_target"] = "trigger_target"


class TriggeringPlayerSelector(_StrictDefinition):
    type: Literal["triggering_player"] = "triggering_player"


class RandomOtherPlayerSelector(_StrictDefinition):
    type: Literal["random_other_player"] = "random_other_player"


class ChoiceSelector(_StrictDefinition):
    stage: Literal[BindingStage.PRE_STACK, BindingStage.RESOLUTION] = (
        BindingStage.PRE_STACK
    )
    optional: bool = False


class ChosenPlayerSelector(ChoiceSelector):
    type: Literal["chosen_player"] = "chosen_player"


class ChosenItemSelector(ChoiceSelector):
    type: Literal["chosen_item"] = "chosen_item"


class ChosenMonsterSelector(ChoiceSelector):
    type: Literal["chosen_monster"] = "chosen_monster"


class ChosenSoulSelector(ChoiceSelector):
    type: Literal["chosen_soul"] = "chosen_soul"
    player_target_index: int = Field(default=0, ge=0)


class ChosenDeckSelector(ChoiceSelector):
    type: Literal["chosen_deck"] = "chosen_deck"


class AllMonstersSelector(_StrictDefinition):
    type: Literal["all_monsters"] = "all_monsters"
    stage: Literal[BindingStage.PRE_STACK, BindingStage.RESOLUTION] = (
        BindingStage.PRE_STACK
    )


TargetSelectorDefinition = Annotated[
    Union[
        SourceSelector,
        ControllerSelector,
        ActivePlayerSelector,
        TriggerTargetSelector,
        TriggeringPlayerSelector,
        RandomOtherPlayerSelector,
        ChosenPlayerSelector,
        ChosenItemSelector,
        ChosenMonsterSelector,
        ChosenSoulSelector,
        ChosenDeckSelector,
        AllMonstersSelector,
    ],
    Field(discriminator="type"),
]


class TapSourceCost(_StrictDefinition):
    type: Literal["tap_source"] = "tap_source"


class PayCentsCost(_StrictDefinition):
    type: Literal["pay_cents"] = "pay_cents"
    amount: int = Field(gt=0)


class RemoveSourceCountersCost(_StrictDefinition):
    type: Literal["remove_source_counters"] = "remove_source_counters"
    counter: str = Field(min_length=1)
    amount: int = Field(gt=0)


class DestroyItemsCost(_StrictDefinition):
    type: Literal["destroy_items"] = "destroy_items"
    amount: int = Field(gt=0)


class GiveItemsCost(_StrictDefinition):
    type: Literal["give_items"] = "give_items"
    amount: int = Field(gt=0)


ItemCost = DestroyItemsCost | GiveItemsCost

CostDefinition = Annotated[
    TapSourceCost | PayCentsCost | RemoveSourceCountersCost | ItemCost,
    Field(discriminator="type"),
]


class ForceEndTurnDefinition(_StrictDefinition):
    type: Literal["force_end_turn"] = "force_end_turn"


class ScheduleTurnDefinition(_StrictDefinition):
    type: Literal["extra_turn", "skip_turn"]


class GrantAttackDefinition(_StrictDefinition):
    type: Literal["grant_attack"] = "grant_attack"


class GrantDeckAttackEffect(_StrictDefinition):
    type: Literal["grant_deck_attack"] = "grant_deck_attack"
    required: bool = False


class ModifyEventAmountEffect(_StrictDefinition):
    type: Literal["modify_event_amount"] = "modify_event_amount"
    delta: int


class PreventEventEffect(_StrictDefinition):
    type: Literal["prevent_event"] = "prevent_event"


class PreventDamageOnRollEffect(_StrictDefinition):
    type: Literal["prevent_damage_on_roll"] = "prevent_damage_on_roll"
    face: int = Field(ge=1, le=6)


class DoubleMonsterRewardsEffect(_StrictDefinition):
    type: Literal["double_monster_rewards"] = "double_monster_rewards"


class PreventDamageDefinition(_StrictDefinition):
    """Prevent up to ``amount`` of the next damage instance to the chosen player."""

    type: Literal["prevent_next_instance"] = "prevent_next_instance"
    amount: int = Field(gt=0)


class PayHpDefinition(_StrictDefinition):
    """The controller pays HP on resolution. Without enough HP the ability stops."""

    type: Literal["pay_hp"] = "pay_hp"
    hp: int = Field(gt=0)


class KillPlayerEffect(_StrictDefinition):
    type: Literal["kill_player"] = "kill_player"


class HealEffect(_StrictDefinition):
    type: Literal["heal"] = "heal"
    amount: int = Field(gt=0)


class HealSourceEffect(_StrictDefinition):
    type: Literal["heal_source"] = "heal_source"
    amount: int = Field(gt=0)


class DealDamageEffect(_StrictDefinition):
    type: Literal["deal_damage"] = "deal_damage"
    amount: int = Field(gt=0)
    damage_type: Literal["combat", "ability"] = "ability"


class DamageEachPlayerDefinition(_StrictDefinition):
    """The source of the ability deals damage to each player, in turn order."""

    type: Literal["damage_each_player"] = "damage_each_player"
    amount: int = Field(gt=0)


class ChangeCentsDefinition(_StrictDefinition):
    """The one bound player gains or loses cents. A loss is not a payment."""

    type: Literal["gain_cents", "lose_cents"]
    amount: int = Field(gt=0)


class DestroyItemEffect(_StrictDefinition):
    type: Literal["destroy_item"] = "destroy_item"


class ForceAttackEffect(_StrictDefinition):
    type: Literal["force_attack"] = "force_attack"


class AssignCurseDefinition(_StrictDefinition):
    type: Literal["assign_curse"] = "assign_curse"


class DiscardCurseDefinition(_StrictDefinition):
    type: Literal["discard_curse"] = "discard_curse"


class DestroySoulEffect(_StrictDefinition):
    type: Literal["destroy_soul"] = "destroy_soul"


class DestroySourceEffect(_StrictDefinition):
    type: Literal["destroy_source"] = "destroy_source"


class ModifyMonsterGroupStatsEffect(_StrictDefinition):
    type: Literal["modify_monster_group_stats"] = "modify_monster_group_stats"
    attack_delta: int = 0
    evade_delta: int = 0
    duration: Literal["end_of_turn"] = "end_of_turn"


class ModifySourceStatsEffect(_StrictDefinition):
    type: Literal["modify_source_stats"] = "modify_source_stats"
    attack_delta: int = 0
    evade_delta: int = 0
    duration: Literal["immediate", "end_of_turn", "permanent"] = "immediate"


class DiscardLootFromHandDefinition(_StrictDefinition):
    type: Literal["discard_loot_from_hand"] = "discard_loot_from_hand"
    player_target_index: int = Field(default=0, ge=0)


class HandOperationDefinition(_StrictDefinition):
    type: Literal["hand_operation"] = "hand_operation"
    operation: Literal[
        "rotate_left",
        "look_and_swap",
        "put_on_deck",
        "give_to_controller",
        "steal_at_random",
    ]


class VoteToDestroyItemDefinition(_StrictDefinition):
    type: Literal["vote_to_destroy_item"] = "vote_to_destroy_item"


class SwapSourceItemDefinition(_StrictDefinition):
    type: Literal["swap_source_item"] = "swap_source_item"


class DrawControllerLootDefinition(_StrictDefinition):
    type: Literal["draw_controller_loot"] = "draw_controller_loot"


class PileOperationEffect(_StrictDefinition):
    type: Literal["pile_operation"] = "pile_operation"
    operation: Literal[
        "look",
        "reveal",
        "reorder",
        "one_on_top",
        "search",
        "look_and_bottom",
        "return_non_event_monsters",
    ]
    deck: DeckKind
    pile: PileKind = "deck"
    count: int | None = Field(default=None, ge=1)
    card_ids: tuple[str, ...] = ()
    guppy: bool = False  # a search finds only Guppy items
    destination: PileDestination | Literal["gain"] = "top"
    optional: bool = False
    shuffle_after: bool = False

    @model_validator(mode="after")
    def validate_monster_return(self) -> PileOperationEffect:
        if self.operation == "return_non_event_monsters" and (
            self.deck != "monster" or self.pile != "discard" or self.count is not None
        ):
            raise ValueError("returning monsters requires the full monster discard")
        return self

    @model_validator(mode="after")
    def validate_look_and_bottom(self) -> PileOperationEffect:
        if self.operation == "look_and_bottom" and (
            self.pile != "deck" or self.count != 1
        ):
            raise ValueError("looking and bottoming requires exactly the deck top")
        return self

    @model_validator(mode="after")
    def validate_one_on_top(self) -> PileOperationEffect:
        if self.operation == "one_on_top" and (self.pile != "deck" or self.optional):
            raise ValueError(
                "putting one card on top is a mandatory choice from a deck"
            )
        return self

    @model_validator(mode="after")
    def validate_scope(self) -> PileOperationEffect:
        windows = ("look", "reveal", "reorder", "one_on_top")
        if self.count is None and self.operation in windows:
            raise ValueError(f"{self.operation} requires a finite count")
        if self.operation != "search" and (
            self.card_ids
            or self.guppy
            or self.destination != "top"
            or self.shuffle_after
        ):
            raise ValueError("search options require a search operation")
        if self.pile != "deck" and self.shuffle_after:
            raise ValueError("only a deck can be shuffled after searching")
        return self

    @model_validator(mode="after")
    def validate_gain(self) -> PileOperationEffect:
        if self.destination == "gain" and self.deck != "treasure":
            raise ValueError("only a treasure can be gained as an item")
        return self


class MovePileTopDefinition(_StrictDefinition):
    """Move the top card of the bound deck or discard on top of the other one."""

    type: Literal["move_pile_top"] = "move_pile_top"


class ExpandSlotsEffect(_StrictDefinition):
    type: Literal["expand_slots"] = "expand_slots"
    slots: Literal["shop", "monster"]


class MoveCardEffect(_StrictDefinition):
    type: Literal["move_card"] = "move_card"
    destination: PileDestination
    target_index: int = Field(default=0, ge=0)


class LookAtDeckTopPermission(_StrictDefinition):
    type: Literal["look_at_deck_top"] = "look_at_deck_top"
    deck: DeckKind


class ModifyAttackRollEffect(_StrictDefinition):
    type: Literal["modify_attack_roll"] = "modify_attack_roll"
    amount: int


class ModifyRollEffect(_StrictDefinition):
    type: Literal["modify_roll"] = "modify_roll"
    amount: int


class ModifyControllerLimitsEffect(_StrictDefinition):
    type: Literal["modify_controller_limits"] = "modify_controller_limits"
    hand_limit_delta: int = 0
    loot_plays_delta: int = 0
    attacks_delta: int = 0
    purchases_delta: int = 0
    shop_cost_delta: int = 0


class LimitDamageTakenEffect(_StrictDefinition):
    type: Literal["limit_damage_taken"] = "limit_damage_taken"
    maximum: int = Field(gt=0)


class ModifyControllerStatsEffect(_StrictDefinition):
    type: Literal["modify_controller_stats"] = "modify_controller_stats"
    attack_delta: int = 0
    max_hp_delta: int = Field(default=0, ge=0)


class ModifyMonsterStatsStaticEffect(_StrictDefinition):
    type: Literal["modify_monster_stats_static"] = "modify_monster_stats_static"
    attack_delta: int = 0
    evade_delta: int = 0
    max_hp_delta: int = Field(default=0, ge=0)


class ModifyArenaEvasionEffect(_StrictDefinition):
    type: Literal["modify_arena_evasion"] = "modify_arena_evasion"
    amount: int


class RestrictMonsterAttackEffect(_StrictDefinition):
    type: Literal["restrict_monster_attack"] = "restrict_monster_attack"
    minimum_attacker_hand_size: int = Field(default=0, ge=0)


class TransferItemDefinition(_StrictDefinition):
    type: Literal["transfer_item"] = "transfer_item"
    item_target_index: int = Field(default=0, ge=0)
    destination_target_index: int = Field(default=1, ge=0)


EffectDefinition = Annotated[
    GrantDeckAttackEffect
    | GrantAttackDefinition
    | ScheduleTurnDefinition
    | ForceEndTurnDefinition
    | DealDamageEffect
    | DamageEachPlayerDefinition
    | ChangeCentsDefinition
    | ModifyEventAmountEffect
    | PreventEventEffect
    | PreventDamageOnRollEffect
    | PreventDamageDefinition
    | PayHpDefinition
    | HealEffect
    | KillPlayerEffect
    | DoubleMonsterRewardsEffect
    | HealSourceEffect
    | DestroyItemEffect
    | ForceAttackEffect
    | DestroySoulEffect
    | AssignCurseDefinition
    | DiscardCurseDefinition
    | DestroySourceEffect
    | ModifySourceStatsEffect
    | ModifyMonsterGroupStatsEffect
    | DiscardLootFromHandDefinition
    | HandOperationDefinition
    | VoteToDestroyItemDefinition
    | SwapSourceItemDefinition
    | DrawControllerLootDefinition
    | PileOperationEffect
    | MovePileTopDefinition
    | ExpandSlotsEffect
    | MoveCardEffect
    | LookAtDeckTopPermission
    | ModifyAttackRollEffect
    | ModifyRollEffect
    | ModifyControllerLimitsEffect
    | LimitDamageTakenEffect
    | ModifyControllerStatsEffect
    | ModifyMonsterStatsStaticEffect
    | ModifyArenaEvasionEffect
    | RestrictMonsterAttackEffect
    | TransferItemDefinition,
    Field(discriminator="type"),
]


_PLAYER_SELECTORS = (
    ControllerSelector,
    ActivePlayerSelector,
    TriggerTargetSelector,
    TriggeringPlayerSelector,
    RandomOtherPlayerSelector,
    ChosenPlayerSelector,
)


def _supports_controller_condition(effect: EffectDefinition) -> bool:
    if isinstance(effect, ModifyControllerStatsEffect):
        return effect.max_hp_delta == 0
    return isinstance(effect, ModifyAttackRollEffect)


class UsageLimitDefinition(_StrictDefinition):
    max_uses: int = Field(gt=0)
    reset: Literal["each_turn", "never"] = "never"


class AbilityDefinition(_StrictDefinition):
    ability_id: str = Field(min_length=1)
    kind: AbilityKind
    trigger: EventTriggerDefinition | None = None
    conditions: tuple[ConditionDefinition, ...] = ()
    costs: tuple[CostDefinition, ...] = ()
    targets: tuple[TargetSelectorDefinition, ...] = ()
    effects: tuple[EffectDefinition, ...] = Field(min_length=1)
    usage_limit: UsageLimitDefinition | None = None

    @model_validator(mode="after")
    def validate_shape(self) -> "AbilityDefinition":
        has_trigger = self.trigger is not None
        if (
            self.kind in {AbilityKind.TRIGGERED, AbilityKind.REPLACEMENT}
            and not has_trigger
        ):
            raise ValueError(f"{self.kind.value} abilities require a trigger")
        if self.kind in {AbilityKind.ACTIVATED, AbilityKind.STATIC} and has_trigger:
            raise ValueError(f"{self.kind.value} abilities cannot declare a trigger")
        if self.kind is not AbilityKind.ACTIVATED and self.costs:
            raise ValueError("only activated abilities can declare costs")
        self._validate_sequence_effects()
        self._validate_cents_effects()
        self._validate_static_effects()
        self._validate_live_conditions()
        self._validate_attack_occurrences()
        self._validate_rolled_prevention()
        return self

    def validate_stat_source(
        self, card_id: CardId, source_zone: Literal["item", "monster_slot", "event"]
    ) -> None:
        if (
            self.conditions
            and self.kind is AbilityKind.STATIC
            and source_zone != "item"
        ):
            raise ValueError(f"{card_id}: continuous conditions require an item source")
        for effect in self.effects:
            if (
                isinstance(
                    effect,
                    (
                        ModifyControllerStatsEffect,
                        ModifyControllerLimitsEffect,
                        ModifyRollEffect,
                    ),
                )
                and source_zone != "item"
            ) or (
                isinstance(
                    effect,
                    (
                        ModifyArenaEvasionEffect,
                        ModifyMonsterStatsStaticEffect,
                        RestrictMonsterAttackEffect,
                    ),
                )
                and source_zone != "monster_slot"
            ):
                raise ValueError(
                    f"{card_id}: {self.ability_id} has a continuous effect for a different source zone"
                )

    def _validate_sequence_effects(self) -> None:
        if self.kind is not AbilityKind.TRIGGERED and any(
            isinstance(effect, DiscardLootFromHandDefinition) for effect in self.effects
        ):
            raise ValueError("discard_loot_from_hand requires a triggered ability")
        if self.kind is not AbilityKind.TRIGGERED and any(
            isinstance(effect, (HandOperationDefinition, VoteToDestroyItemDefinition))
            for effect in self.effects
        ):
            raise ValueError("hand operations and voting require a printed sequence")

    def _validate_cents_effects(self) -> None:
        if any(isinstance(effect, ChangeCentsDefinition) for effect in self.effects):
            players = sum(isinstance(t, _PLAYER_SELECTORS) for t in self.targets)
            if self.kind is not AbilityKind.TRIGGERED or players != 1:
                raise ValueError(
                    "gaining or losing cents requires a triggered ability with one player target"
                )

    def _validate_static_effects(self) -> None:
        if any(
            isinstance(
                effect,
                (
                    LookAtDeckTopPermission,
                    ModifyAttackRollEffect,
                    ModifyRollEffect,
                    LimitDamageTakenEffect,
                    ModifyControllerStatsEffect,
                    ModifyControllerLimitsEffect,
                    ModifyMonsterStatsStaticEffect,
                    RestrictMonsterAttackEffect,
                    ModifyArenaEvasionEffect,
                ),
            )
            for effect in self.effects
        ) and (
            self.kind is not AbilityKind.STATIC
            or self.targets
            or self.usage_limit is not None
        ):
            raise ValueError(
                "continuous effects must be static abilities without targets or usage limits"
            )

    def _validate_live_conditions(self) -> None:
        live_conditions = tuple(
            condition
            for condition in self.conditions
            if isinstance(
                condition,
                (
                    ControllerResourceEqualsCondition,
                    AttackRollOccurrenceCondition,
                    SourceCounterAtLeastCondition,
                ),
            )
        )
        if self.kind is not AbilityKind.STATIC:
            if live_conditions:
                raise ValueError("continuous conditions require a static ability")
            return
        if not self.conditions:
            return
        if live_conditions != self.conditions or not all(
            _supports_controller_condition(effect) for effect in self.effects
        ):
            raise ValueError("unsupported continuous condition or effect")

    def _validate_attack_occurrences(self) -> None:
        if any(
            isinstance(condition, AttackRollOccurrenceCondition)
            for condition in self.conditions
        ) and any(
            not isinstance(effect, ModifyControllerStatsEffect)
            for effect in self.effects
        ):
            raise ValueError(
                "attack roll occurrence conditions require an ATK modifier"
            )

    def _validate_rolled_prevention(self) -> None:
        if any(
            isinstance(effect, PreventDamageOnRollEffect) for effect in self.effects
        ) and (
            self.kind is not AbilityKind.REPLACEMENT
            or self.trigger is None
            or self.trigger.event_type != "DamageWouldBeDealt"
            or len(self.effects) != 1
            or self.targets
        ):
            raise ValueError(
                "rolled prevention requires a standalone damage replacement"
            )


@dataclass(frozen=True, slots=True)
class AbilitySource:
    card_ref: CardRef
    zone: str
    zone_entry_id: str


@dataclass(slots=True)
class AbilityInstance:
    instance_id: str
    definition: AbilityDefinition
    source: AbilitySource
    controller_id: PlayerId
    uses: int = 0
    last_used_turn: int | None = None

    def can_use(self, turn_number: int) -> bool:
        limit = self.definition.usage_limit
        if limit is None:
            return True
        if limit.reset == "each_turn" and self.last_used_turn != turn_number:
            return True
        return self.uses < limit.max_uses

    def record_use(self, turn_number: int) -> None:
        if not self.can_use(turn_number):
            raise ValueError("ability usage limit reached")
        limit = self.definition.usage_limit
        if (
            limit is not None
            and limit.reset == "each_turn"
            and self.last_used_turn != turn_number
        ):
            self.uses = 0
        self.uses += 1
        self.last_used_turn = turn_number


@dataclass(frozen=True, slots=True)
class AbilityContext:
    ability_instance_id: str
    source: AbilitySource
    controller_id: PlayerId
    triggering_event: Event | None = None
    selected_targets: tuple[AnyTarget, ...] = ()
    usage_count: int = 0
    ability_id: str | None = None
    active_player_id: PlayerId | None = None
    priority_holder_id: PlayerId | None = None
    source_controller_id: PlayerId | None = None
    triggering_player_id: PlayerId | None = None
    roller_id: PlayerId | None = None
    decision_owner_id: PlayerId | None = None
    payer_id: PlayerId | None = None
    beneficiary_id: PlayerId | None = None
    decision_results: tuple[DecisionResult, ...] = ()
    source_target: AnyTarget | None = None
    execution_stack_id: int | None = None

    @classmethod
    def capture(
        cls,
        ability: AbilityInstance,
        *,
        event: Event,
        active_player_id: PlayerId | None,
        priority_holder_id: PlayerId | None,
        triggering_player: PlayerId | None = None,
    ) -> AbilityContext:
        controller = (
            active_player_id
            if ability.source.zone == "monster_slot" and active_player_id is not None
            else ability.controller_id
        )
        if isinstance(event, (ItemActivated, CharacterActivated)):
            triggering_player = event.player_id
        elif isinstance(event, RollFinalized):
            triggering_player = event.roller
        elif isinstance(
            event,
            (
                CombatRollResult,
                MonsterDied,
                MonsterDeathWouldOccur,
            ),
        ):
            triggering_player = event.attacker_id
        elif isinstance(event, (DamageDealt, DamageWouldBeDealt)):
            triggering_player = event.source_player_id

        return cls(
            ability_instance_id=ability.instance_id,
            source=ability.source,
            controller_id=controller,
            triggering_event=event,
            usage_count=ability.uses,
            ability_id=ability.definition.ability_id,
            active_player_id=active_player_id,
            priority_holder_id=priority_holder_id,
            triggering_player_id=triggering_player,
            roller_id=(
                triggering_player
                if isinstance(event, (CombatRollResult, RollFinalized))
                else None
            ),
        )
