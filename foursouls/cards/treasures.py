from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field

from foursouls.model.abilities import (
    AbilityDefinition,
    AbilityKind,
    CostDefinition,
    TapSourceCost,
)
from foursouls.model.refs import CardId
from foursouls.model.stack_metadata import ActivationMode, CancellationScope

# ── Card ID constants ─────────────────────────────────────────────────────────

DRY_BABY = CardId("DRY_BABY")
EYE_OF_GREED = CardId("EYE_OF_GREED")
THE_DEAD_CAT = CardId("THE_DEAD_CAT")
MAMA_MEGA = CardId("MAMA_MEGA")
TECH_X = CardId("TECH_X")
MAGIC_MUSHROOM = CardId("MAGIC_MUSHROOM")
MEAT_BANG = CardId("MEAT!")
LUCKY_FOOT = CardId("LUCKY_FOOT")
GODHEAD = CardId("GODHEAD")
LIL_BATTERY = CardId("LIL_BATTERY")
NO = CardId("NO!")

# Starting Eternals
THE_D6 = CardId("THE_D6")
YUM_HEART = CardId("YUM_HEART")
SLEIGHT_OF_HAND = CardId("SLEIGHT_OF_HAND")
THE_CURSE = CardId("THE_CURSE")


# ── Blueprint ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ItemActivation:
    ability_id: str
    costs: tuple[CostDefinition, ...]
    make_effect: Callable
    target_type: str | None = None
    cancellation_scope: CancellationScope | None = None
    inspection_effect: str = ""
    description: str = ""

    @property
    def mode(self) -> ActivationMode:
        return (
            ActivationMode.TAP
            if any(isinstance(cost, TapSourceCost) for cost in self.costs)
            else ActivationMode.PAID
        )


@dataclass(slots=True)
class TreasureDef:
    """Definition of a treasure card.

    Instances are singletons (one per card type); runtime state lives in
    ItemInPlay. All callable hooks are optional and default to None (no-op).

    recharge_on controls when tapped copies untap each turn:
      "start_of_turn"  — default
      "end_of_turn"    — e.g. The D6, Yum Heart, Book of Belial

    is_one_use=True: the item is destroyed when its tap effect resolves.

    eternal=True: item cannot be destroyed or discarded (starting Eternals).

    is_guppy=True: counts toward the 2-Guppy threshold for Soul of Guppy.

    tap_target_type controls how legality emits ActivateItem commands:
      None              — no target; emit a single ActivateItem
      "player"          — emit one ActivateItem per player
      "other_player"    — emit one per player except the one who activates it
      "player_or_monster" — emit one per player + one per occupied non-event slot
      "roll"            — emit one per pending die
      "non_attack_roll" — emit one per pending non-attack die

    make_tap_effect(target, game) → Effect: produces the Effect pushed onto
      the stack when the item is activated. None means the tap is a no-op stub.
      aoe_damage returns an InteractiveInstruction for the printed sequence.
    """

    card_id: CardId
    name: str
    recharge_on: str = "start_of_turn"
    is_one_use: bool = False
    eternal: bool = False
    is_guppy: bool = False
    tap_effect_description: Optional[str] = None
    tap_target_type: Optional[str] = field(default=None, compare=False)
    make_tap_effect: Optional[Callable] = field(default=None, compare=False)
    on_enters_play: Optional[Callable] = field(default=None, compare=False)
    on_start_of_turn: Optional[Callable] = field(default=None, compare=False)
    on_roll: Optional[Callable] = field(default=None, compare=False)
    on_character_tap: Optional[Callable] = field(default=None, compare=False)
    starting_counters: dict[str, int] = field(default_factory=dict)
    tap_requires_source_destruction: bool = False
    activations: tuple[ItemActivation, ...] = ()

    abilities: tuple[AbilityDefinition, ...] = ()
    inspection_effects: tuple[str, ...] = ()

    def activation(self, ability_id: str | None) -> ItemActivation | None:
        if ability_id is None and self.activations:
            return None
        return next(
            (
                a
                for a in self.activation_options()
                if a.ability_id == (ability_id or "tap")
            ),
            None,
        )

    def activation_options(self) -> tuple[ItemActivation, ...]:
        if self.make_tap_effect is None:
            return self.activations
        return (
            ItemActivation(
                "tap",
                (TapSourceCost(),),
                self.make_tap_effect,
                self.tap_target_type,
                description=self.tap_effect_description or "",
            ),
            *self.activations,
        )


# ── YAML schema (Pydantic) ────────────────────────────────────────────────────


class _TreasureEffect(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str


class _TreasureHook(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str


class _ItemActivationEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ability_id: str = Field(min_length=1)
    costs: tuple[CostDefinition, ...] = Field(min_length=1)
    target_type: (
        Literal[
            "player",
            "other_player",
            "player_or_monster",
            "roll",
            "non_attack_roll",
            "opponent_item",
            "discard",
        ]
        | None
    ) = None
    cancellation_scope: CancellationScope | None = None
    effect: _TreasureEffect
    description: str = ""


def _build_targeted_effect(effect: _TreasureEffect, target_type: str | None):
    from foursouls.cards.treasure_handlers import build_tap_effect

    config = effect.model_dump()
    make_effect = build_tap_effect(config)
    if target_type != "player" and any(
        instruction["type"] in ("gain_cents", "lose_cents")
        for instruction in config.get("instructions", ())
    ):
        raise ValueError("gaining or losing cents requires a player target")
    return make_effect


def _build_activation(entry: _ItemActivationEntry) -> ItemActivation:
    if entry.effect.type == "cancel_stack_item":
        scope = entry.cancellation_scope
        if scope is None or entry.target_type is not None:
            raise ValueError("cancellation abilities require their own target scope")

        def make_effect(target, game):
            from foursouls.rulesets.common.effects import build_cancellation_effect

            return build_cancellation_effect(target, game.stack, game.log, scope)
    else:
        if entry.cancellation_scope is not None:
            raise ValueError("only cancellation effects accept a cancellation scope")
        make_effect = _build_targeted_effect(entry.effect, entry.target_type)
    return ItemActivation(
        entry.ability_id,
        entry.costs,
        make_effect,
        entry.target_type,
        entry.cancellation_scope,
        entry.effect.model_dump_json(),
        entry.description or entry.effect.type.replace("_", " ").capitalize(),
    )


class _TreasureEntry(BaseModel):
    abilities: tuple[AbilityDefinition, ...] = ()
    activations: tuple[_ItemActivationEntry, ...] = ()
    name: str
    recharge_on: str = "start_of_turn"
    is_one_use: bool = False
    eternal: bool = False
    is_guppy: bool = False
    tap_target_type: Optional[str] = None
    tap_effect_description: Optional[str] = None
    tap_effect: Optional[_TreasureEffect] = None
    tap_requires_source_destruction: bool = False
    on_enters_play: Optional[_TreasureHook] = None
    on_start_of_turn: Optional[_TreasureHook] = None
    on_roll: Optional[_TreasureHook] = None
    on_character_tap: Optional[_TreasureHook] = None
    starting_counters: dict[str, int] = Field(default_factory=dict)

    def inspection_effects(self) -> tuple[str, ...]:
        return tuple(
            json.dumps({"window": window, **effect.model_dump()}, ensure_ascii=False)
            for window, effect in (
                ("tap", self.tap_effect),
                ("enters play", self.on_enters_play),
                ("start of turn", self.on_start_of_turn),
                ("roll", self.on_roll),
                ("character tap", self.on_character_tap),
            )
            if effect is not None
        )

    def _validate_group_damage(self, card_id: CardId) -> None:
        """Only the printed sequence of a source-destroying tap can run it."""
        if any(ability.effect.type == "aoe_damage" for ability in self.activations) or (
            self.tap_effect is not None
            and self.tap_effect.type == "aoe_damage"
            and not self.tap_requires_source_destruction
        ):
            raise ValueError(
                f"aoe_damage on {card_id} requires a tap that destroys its source"
            )

    def build_activations(self, card_id: CardId) -> tuple[ItemActivation, ...]:
        self._validate_group_damage(card_id)
        ids = [ability.ability_id for ability in self.activations]
        if self.tap_effect is not None:
            ids.append("tap")
        for ability in self.abilities:
            ability.validate_stat_source(card_id, "item")
            if ability.kind not in (AbilityKind.TRIGGERED, AbilityKind.STATIC):
                raise ValueError(f"unsupported item ability kind on {card_id}")
            ids.append(ability.ability_id)
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate ability ID on {card_id}")
        return tuple(map(_build_activation, self.activations))


# ── Registry loader ───────────────────────────────────────────────────────────


def _load_registry(data_path: Path | None = None) -> dict[CardId, TreasureDef]:
    from foursouls.cards.treasure_handlers import build_lifecycle_hook

    data_path = data_path or Path(__file__).parent.parent / "data" / "treasures.yaml"
    raw: dict = yaml.safe_load(data_path.read_text(encoding="utf-8"))

    registry: dict[CardId, TreasureDef] = {}
    for card_id_str, entry_dict in raw.items():
        card_id = CardId(card_id_str)
        entry = _TreasureEntry.model_validate(entry_dict or {})

        registry[card_id] = TreasureDef(
            activations=entry.build_activations(card_id),
            abilities=entry.abilities,
            inspection_effects=entry.inspection_effects(),
            card_id=card_id,
            name=entry.name,
            recharge_on=entry.recharge_on,
            is_one_use=entry.is_one_use,
            eternal=entry.eternal,
            is_guppy=entry.is_guppy,
            tap_target_type=entry.tap_target_type,
            tap_requires_source_destruction=entry.tap_requires_source_destruction,
            tap_effect_description=entry.tap_effect_description,
            make_tap_effect=_build_targeted_effect(
                entry.tap_effect, entry.tap_target_type
            )
            if entry.tap_effect
            else None,
            on_enters_play=build_lifecycle_hook(
                "on_enters_play", entry.on_enters_play.model_dump()
            )
            if entry.on_enters_play
            else None,
            on_start_of_turn=build_lifecycle_hook(
                "on_start_of_turn", entry.on_start_of_turn.model_dump()
            )
            if entry.on_start_of_turn
            else None,
            on_roll=build_lifecycle_hook("on_roll", entry.on_roll.model_dump())
            if entry.on_roll
            else None,
            on_character_tap=build_lifecycle_hook(
                "on_character_tap", entry.on_character_tap.model_dump()
            )
            if entry.on_character_tap
            else None,
            starting_counters=entry.starting_counters,
        )

    return registry


TREASURE_REGISTRY: dict[CardId, TreasureDef] = _load_registry()
