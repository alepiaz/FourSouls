from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from foursouls.model.abilities import AbilityDefinition, PileOperationEffect
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.refs import CardId, CardRef

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.engine.printed_sequence import PrintedSequence
    from foursouls.model.effects import Effect
    from foursouls.model.stack_metadata import StackMetadata

# ── Card ID constants ─────────────────────────────────────────────────────────

DINGA = CardId("DINGA")
DINGA_V1 = CardId("DINGA_V1")
ATTACK_FLY = CardId("ATTACK_FLY")
BOOM_FLY = CardId("BOOM_FLY")
CLOTTY = CardId("CLOTTY")
DIP = CardId("DIP")
PALE_FATTY = CardId("PALE_FATTY")
RED_HOST = CardId("RED_HOST")
MULLIBOIL = CardId("MULLIBOIL")
FLY = CardId("FLY")
GAPER = CardId("GAPER")
SPIDER = CardId("SPIDER")
HORF = CardId("HORF")
BIG_SPIDER = CardId("BIG_SPIDER")
BONY = CardId("BONY")
MEGA_FATTY = CardId("MEGA_FATTY")
CARRION_QUEEN = CardId("CARRION_QUEEN")
THE_BLOAT = CardId("THE_BLOAT")
CURSED_GAPER = CardId("CURSED_GAPER")
CURSED_PSY_HORF = CardId("CURSED_PSY_HORF")
WIZOOB = CardId("WIZOOB")
HOLY_DINGA = CardId("HOLY_DINGA")
THE_DUKE_OF_FLIES = CardId("THE_DUKE_OF_FLIES")
DEATH = CardId("DEATH")

# Boss card IDs
MONSTRO = CardId("MONSTRO")  # Base Game V2
HEADLESS_HORSEMAN = CardId("HEADLESS_HORSEMAN")  # Four Souls+ V2

# Event card IDs
CURSED_CHEST = CardId("CURSED_CHEST")  # bad: 1-3: 1 dmg; 4-5: 2 dmg; 6: Guppy item
WE_NEED_TO_GO_DEEPER = CardId("WE_NEED_TO_GO_DEEPER")  # good: reset attack_used

# ── Blueprint ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class MonsterDef:
    card_id: CardId
    base_hp: int
    evade: int
    attack: int
    has_soul: bool
    reward_coin: int = 0
    reward_loot: int = 0  # loot cards drawn by attacker on kill (e.g. Spider)
    reward_treasure: int = (
        0  # treasure cards drawn by attacker on kill (e.g. Headless Horseman)
    )
    is_boss: bool = False
    is_event: bool = False
    abilities: tuple[AbilityDefinition, ...] = ()
    event_effect: Callable[[Game, StackMetadata], Effect | PrintedSequence] | None = (
        field(default=None, compare=False, hash=False)
    )
    inspection_effect: str = ""
    soul_value: int = 1
    reward_coin_roll: bool = False
    is_curse: bool = False


# ── YAML schema (Pydantic) ────────────────────────────────────────────────────


class _AbilityConfig(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str

    @model_validator(mode="after")
    def validate_inline_branches(self) -> _AbilityConfig:
        if self.type != "roll_branches":
            return self
        branches = (self.model_extra or {}).get("branches", {})
        for face, branch in branches.items():
            if branch.get("type") == "pile_operation":
                PileOperationEffect.model_validate(branch)
            if branch.get("type") == "draw_loot":
                count = branch.get("count", 1)
                if type(count) is not int or count < 1:
                    raise ValueError(
                        f"draw_loot count for face {face} must be a positive integer"
                    )
        return self


class _MonsterEntry(BaseModel):
    base_hp: int = 0
    evade: int = 0
    attack: int = 0
    has_soul: bool = False
    soul_value: int = Field(default=1, ge=0)
    reward_coin: int = Field(default=0, ge=0)
    reward_coin_roll: bool = False
    reward_loot: int = Field(default=0, ge=0)
    reward_treasure: int = Field(default=0, ge=0)
    is_boss: bool = False
    is_event: bool = False
    is_curse: bool = False
    abilities: tuple[AbilityDefinition, ...] = ()
    event_effect: Optional[_AbilityConfig] = None


# ── Registry loader ───────────────────────────────────────────────────────────


def _load_registry(data_path: Path | None = None) -> dict[CardId, MonsterDef]:
    from foursouls.cards.ability_handlers import build_event_effect

    if data_path is None:
        data_path = Path(__file__).parent.parent / "data" / "monsters.yaml"
    raw: dict = yaml.safe_load(data_path.read_text(encoding="utf-8"))

    registry: dict[CardId, MonsterDef] = {}
    for card_id_str, entry_dict in raw.items():
        card_id = CardId(card_id_str)
        entry = _MonsterEntry.model_validate(entry_dict or {})
        source_zone = "event" if entry.is_event or entry.is_curse else "monster_slot"
        for ability in entry.abilities:
            ability.validate_stat_source(card_id, source_zone)

        registry[card_id] = MonsterDef(
            card_id=card_id,
            base_hp=entry.base_hp,
            evade=entry.evade,
            attack=entry.attack,
            has_soul=entry.has_soul,
            soul_value=entry.soul_value,
            reward_coin=entry.reward_coin,
            reward_coin_roll=entry.reward_coin_roll,
            reward_loot=entry.reward_loot,
            reward_treasure=entry.reward_treasure,
            is_boss=entry.is_boss,
            is_event=entry.is_event or entry.is_curse,
            is_curse=entry.is_curse,
            abilities=entry.abilities,
            inspection_effect=json.dumps(
                entry.event_effect.model_dump(), ensure_ascii=False
            )
            if entry.event_effect
            else "",
            event_effect=(
                build_event_effect(entry.event_effect.model_dump())
                if entry.event_effect
                else None
            ),
        )

    return registry


_REGISTRY: dict[CardId, MonsterDef] = _load_registry()

# Explicit synthetic fixture fallback only; never the production default.
_DEFAULT = MonsterDef(
    card_id=CardId("__default__"),
    base_hp=1,
    evade=1,
    attack=1,
    reward_coin=0,
    has_soul=False,
)

# ── Lookup ────────────────────────────────────────────────────────────────────


def is_curse(card_id: CardId | None) -> bool:
    definition = _REGISTRY.get(card_id) if card_id is not None else None
    return definition is not None and definition.is_curse


def get_soul_value(card_id: CardId | None) -> int:
    """Return the printed monster soul value, or one for other soul cards."""
    definition = _REGISTRY.get(card_id) if card_id is not None else None
    return definition.soul_value if definition is not None else 1


def prints_one_soul(card_id: CardId | None) -> bool:
    """Say whether a monster card shows the symbol of one soul."""
    definition = _REGISTRY.get(card_id) if card_id is not None else None
    return bool(definition and definition.has_soul and definition.soul_value == 1)


def get_monster_def(
    card_id: Optional[CardId],
    *,
    allow_synthetic_cards: bool = False,
) -> MonsterDef:
    """Resolve a registered ID; only explicit fixtures may use the fallback."""
    from foursouls.cards.validation import validate_card_id

    validate_card_id(
        card_id,
        "monster",
        location="monster definition",
        allow_synthetic_cards=allow_synthetic_cards,
    )
    return _REGISTRY.get(card_id, _DEFAULT)


# ── Factory ───────────────────────────────────────────────────────────────────


def make_monster_in_play(
    card_ref: CardRef,
    *,
    allow_synthetic_cards: bool = False,
) -> MonsterInPlay:
    """Instantiate a registered monster or an explicitly synthetic fixture."""
    from foursouls.cards.validation import validate_card_ref

    validate_card_ref(
        card_ref,
        "monster",
        location="monster factory",
        allow_synthetic_cards=allow_synthetic_cards,
    )
    from foursouls.engine.monster_stats import monster_max_hp

    defn = _REGISTRY.get(card_ref.card_id, _DEFAULT)
    monster = MonsterInPlay(
        card_ref=card_ref,
        base_hp=defn.base_hp,
        current_hp=defn.base_hp,
        evade=defn.evade,
        reward_coin=defn.reward_coin,
        reward_coin_roll=defn.reward_coin_roll,
        has_soul=defn.has_soul,
        attack=defn.attack,
        reward_loot=defn.reward_loot,
        reward_treasure=defn.reward_treasure,
        is_boss=defn.is_boss,
        is_event=defn.is_event,
        abilities=defn.abilities,
    )
    monster.current_hp = monster_max_hp(monster)
    return monster
