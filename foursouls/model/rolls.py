from dataclasses import dataclass, field
from enum import StrEnum

from foursouls.model.refs import PlayerId


class RollCategory(StrEnum):
    ATTACK = "attack"
    NON_ATTACK = "non_attack"


class RollOperation(StrEnum):
    ADD = "add"
    SET = "set"
    FLIP = "flip"
    REROLL = "reroll"


class RollStatus(StrEnum):
    PENDING = "pending"
    PRE_FINAL = "pre_final"
    CONTINUOUS = "continuous"
    FINAL = "final"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class RollChange:
    operation: RollOperation
    before: int
    after: int
    actor: PlayerId


@dataclass(frozen=True, slots=True)
class RollView:
    stack_id: int
    roller: PlayerId
    controller: PlayerId
    category: RollCategory
    initial_value: int
    value: int
    cause_stack_id: int | None
    changes: tuple[RollChange, ...]


@dataclass(slots=True)
class PendingRoll:
    roller: PlayerId
    controller: PlayerId
    category: RollCategory
    initial_value: int
    cause_stack_id: int | None = None
    stack_id: int = field(init=False)
    value: int = field(init=False)
    status: RollStatus = field(default=RollStatus.PENDING, init=False)
    final_value: int | None = field(default=None, init=False)
    changes: list[RollChange] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        if type(self.initial_value) is not int or not 1 <= self.initial_value <= 6:
            raise ValueError("initial roll must be a D6 face")
        self.value = self.initial_value

    def view(self) -> RollView:
        return RollView(
            self.stack_id,
            self.roller,
            self.controller,
            self.category,
            self.initial_value,
            self.value,
            self.cause_stack_id,
            tuple(self.changes),
        )
