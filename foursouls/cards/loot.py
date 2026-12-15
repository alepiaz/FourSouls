from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

import yaml
from pydantic import BaseModel, ConfigDict

from foursouls.model.abilities import AbilityDefinition
from foursouls.model.effects import Effect
from foursouls.model.refs import CardId, CardRef
from foursouls.model.stack_metadata import CancellationScope
from foursouls.model.target import AnyTarget

# ── Card ID constants ─────────────────────────────────────────────────────────

LOOT_COIN = CardId("LOOT_COIN")
TWO_CENTS = CardId("TWO_CENTS")
THREE_CENTS = CardId("THREE_CENTS")
FOUR_CENTS = CardId("FOUR_CENTS")
NICKEL = CardId("NICKEL")
DIME = CardId("DIME")
BOMB_BANG = CardId("BOMB!")
GOLD_BOMB_BANG_BANG = CardId("GOLD_BOMB!!")
SOUL_HEART = CardId("SOUL_HEART")
BLANK_RUNE = CardId("BLANK_RUNE")
BUTTER_BEAN = CardId("BUTTER_BEAN")
DICE_SHARD = CardId("DICE_SHARD")

# ── Blueprint ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class LootDef:
    card_id: CardId
    is_trinket: bool = False
    requires_target: bool = False
    allows_monster_target: bool = False
    cancellation_scope: CancellationScope | None = None
    make_effect: object = field(default=None, compare=False, hash=False)
    allows_roll_target: bool = False
    inspection_effect: str = ""
    abilities: tuple[AbilityDefinition, ...] = ()
    is_guppy: bool = False


# ── YAML schema (Pydantic) ────────────────────────────────────────────────────


class _LootEffect(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str


class _LootEntry(BaseModel):
    is_trinket: bool = False
    is_guppy: bool = False
    requires_target: bool = False
    allows_monster_target: bool = False
    cancellation_scope: CancellationScope | None = None
    allows_roll_target: bool = False
    effect: Optional[_LootEffect] = None
    abilities: tuple[AbilityDefinition, ...] = ()


# ── Registry loader ───────────────────────────────────────────────────────────


def _validate_loot_entry(card_id: CardId, entry: _LootEntry) -> None:
    if entry.is_trinket and entry.effect is not None:
        raise ValueError(f"{card_id}: Trinket item abilities cannot use a loot effect")
    if entry.is_guppy and not entry.is_trinket:
        raise ValueError(f"{card_id}: only Trinkets can have the Guppy tag")
    if entry.abilities and not entry.is_trinket:
        raise ValueError(f"{card_id}: only Trinkets can declare item abilities")
    for ability in entry.abilities:
        ability.validate_stat_source(card_id, "item")


def _load_registry(data_path: Path | None = None) -> dict[CardId, LootDef]:
    from foursouls.cards.loot_handlers import build_loot_effect

    if data_path is None:
        data_path = Path(__file__).parent.parent / "data" / "loot.yaml"
    raw: dict = yaml.safe_load(data_path.read_text(encoding="utf-8"))

    registry: Dict[CardId, LootDef] = {}
    for card_id_str, entry_dict in raw.items():
        card_id = CardId(card_id_str)
        entry = _LootEntry.model_validate(entry_dict or {})
        _validate_loot_entry(card_id, entry)
        registry[card_id] = LootDef(
            abilities=entry.abilities,
            card_id=card_id,
            is_trinket=entry.is_trinket,
            is_guppy=entry.is_guppy,
            requires_target=entry.requires_target,
            allows_monster_target=entry.allows_monster_target,
            cancellation_scope=entry.cancellation_scope,
            allows_roll_target=entry.allows_roll_target,
            inspection_effect=json.dumps(entry.effect.model_dump(), ensure_ascii=False)
            if entry.effect
            else "",
            make_effect=build_loot_effect(entry.effect.model_dump())
            if entry.effect
            else None,
        )

    return registry


_LOOT_REGISTRY: Dict[CardId, LootDef] = _load_registry()


@dataclass(frozen=True, slots=True)
class ItemCharacteristics:
    """Definition-level abilities and tags, independent of physical item state."""

    abilities: tuple[AbilityDefinition, ...] = ()
    is_guppy: bool = False


def item_characteristics(card_id: CardId | None) -> ItemCharacteristics:
    from foursouls.cards.treasures import TREASURE_REGISTRY

    if card_id is None:
        return ItemCharacteristics()
    definition = _LOOT_REGISTRY.get(card_id) or TREASURE_REGISTRY.get(card_id)
    if definition is None:
        return ItemCharacteristics()
    return ItemCharacteristics(definition.abilities, definition.is_guppy)


def item_abilities(card_id: CardId) -> tuple[AbilityDefinition, ...]:
    return item_characteristics(card_id).abilities


def is_trinket(card_id: CardId | None) -> bool:
    if card_id is None:
        return False
    definition = _LOOT_REGISTRY.get(card_id)
    return definition is not None and definition.is_trinket


# ── Targeting metadata ────────────────────────────────────────────────────────


def requires_target(card_id: CardId) -> bool:
    defn = _LOOT_REGISTRY.get(card_id)
    return defn.requires_target if defn is not None else False


def allows_monster_target(card_id: CardId) -> bool:
    defn = _LOOT_REGISTRY.get(card_id)
    return defn.allows_monster_target if defn is not None else False


def cancellation_scope(card_id: CardId) -> CancellationScope | None:
    defn = _LOOT_REGISTRY.get(card_id)
    return defn.cancellation_scope if defn is not None else None


def allows_roll_target(card_id: CardId) -> bool:
    defn = _LOOT_REGISTRY.get(card_id)
    return defn.allows_roll_target if defn is not None else False


# ── Effect factory ────────────────────────────────────────────────────────────


def make_loot_effect(
    card_id: CardId,
    controller_id: Any,
    *,
    target: Optional[AnyTarget] = None,
    monster_slots: Any = None,
    rng: Any = None,
    loot_deck: Any = None,
    log: Any = None,
    stack: Any = None,
    game: Any = None,
    source_card_ref: CardRef | None = None,
) -> Effect:
    """Return the resolved effect for a loot card played by controller_id."""
    defn = _LOOT_REGISTRY.get(card_id)
    if defn is None or (defn.make_effect is None and not defn.is_trinket):
        raise ValueError(f"Unknown loot card_id: {card_id!r}")
    if defn.make_effect is None:
        from foursouls.rulesets.common.effects import NoOpEffect

        return NoOpEffect()
    return defn.make_effect(
        controller_id,
        target=target,
        monster_slots=monster_slots,
        rng=rng,
        loot_deck=loot_deck,
        log=log,
        stack=stack,
        game=game,
        source_card_ref=source_card_ref,
        cancellation_scope=defn.cancellation_scope,
    )
