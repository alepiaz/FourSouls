"""Printed Base Game V2 bonus-soul definitions, independent of deck registries."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from foursouls.model.refs import CardId

SOUL_OF_GREED = CardId("SOUL_OF_GREED")
SOUL_OF_GLUTTONY = CardId("SOUL_OF_GLUTTONY")
SOUL_OF_GUPPY = CardId("SOUL_OF_GUPPY")


class BonusSoulDef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    metric: Literal["cents", "hand_size", "guppy_items"]
    threshold: int = Field(gt=0)
    soul_value: Literal[1]


def _load_registry() -> dict[CardId, BonusSoulDef]:
    path = Path(__file__).parent.parent / "data" / "bonus_souls.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Bonus soul catalog must be a mapping")
    return {
        CardId(key): BonusSoulDef.model_validate(entry) for key, entry in raw.items()
    }


BONUS_SOUL_REGISTRY = _load_registry()


def get_bonus_soul_def(card_id: CardId | None) -> BonusSoulDef:
    if card_id is None or card_id not in BONUS_SOUL_REGISTRY:
        raise ValueError(f"Unknown bonus soul: {card_id!r}")
    return BONUS_SOUL_REGISTRY[card_id]
