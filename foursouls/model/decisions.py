from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from .refs import PlayerId
from .target import DecisionTarget

if TYPE_CHECKING:
    from .abilities import AbilityContext


class BindingStage(StrEnum):
    CAPTURED = "captured"
    PRE_STACK = "pre_stack"
    RESOLUTION = "resolution"


class DecisionKind(StrEnum):
    TARGET = "target"
    TRIGGER_ORDER = "trigger_order"
    REPLACEMENT_ORDER = "replacement_order"
    DEATH_PENALTY = "death_penalty"
    HAND_LIMIT = "hand_limit"
    DESTROY_PAYMENT_ITEM = "destroy_payment_item"
    GIVE_PAYMENT_ITEM = "give_payment_item"
    ITEM_PAYMENT_RECIPIENT = "item_payment_recipient"


class DecisionOutcome(StrEnum):
    SELECTED = "selected"
    DECLINED = "declined"
    NO_ELIGIBLE_TARGET = "no_eligible_target"


@dataclass(frozen=True, slots=True)
class DecisionResult:
    decision_id: int
    owner_id: PlayerId
    outcome: DecisionOutcome
    target: DecisionTarget | None = None


@dataclass(frozen=True, slots=True)
class PendingDecision:
    decision_id: int
    owner_id: PlayerId
    kind: DecisionKind
    stage: BindingStage
    candidates: tuple[DecisionTarget, ...]
    optional: bool
    context: AbilityContext
    trigger_id: int | None = None
    stack_id: int | None = None
