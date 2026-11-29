from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from foursouls.model.abilities import AbilityContext
from foursouls.model.effects import Effect
from foursouls.model.refs import PlayerId
from foursouls.model.stack_metadata import (
    CancellationScope,
    StackKind,
    StackMetadata,
    StackSourceKind,
)

if TYPE_CHECKING:
    from foursouls.engine.printed_sequence import PrintedSequence


@dataclass(frozen=True, slots=True)
class StackItem:
    """One pending effect with immutable identity, controller and provenance."""

    stack_id: int
    controller_id: PlayerId
    metadata: StackMetadata
    effect: Effect | PrintedSequence
    label: str = ""
    context: AbilityContext | None = None


class Stack:
    def __init__(self) -> None:
        self._items: list[StackItem] = []
        self._next_id: int = 1

    def __len__(self) -> int:
        return len(self._items)

    def empty(self) -> bool:
        return not self._items

    def items(self) -> tuple[StackItem, ...]:
        """Read-only stack snapshot, bottom to top."""
        return tuple(self._items)

    def matching(
        self,
        *,
        kind: StackKind | None = None,
        source_kind: StackSourceKind | None = None,
    ) -> tuple[StackItem, ...]:
        """Return semantic matches bottom to top, without applying targeting rules."""
        return tuple(
            item
            for item in self._items
            if (kind is None or item.metadata.kind is kind)
            and (source_kind is None or item.metadata.source_kind is source_kind)
        )

    def top(self) -> Optional[StackItem]:
        return self._items[-1] if self._items else None

    def push(
        self,
        *,
        controller_id: PlayerId,
        metadata: StackMetadata,
        effect: Effect | PrintedSequence,
        label: str = "",
        context: AbilityContext | None = None,
    ) -> StackItem:
        item = StackItem(
            stack_id=self._next_id,
            controller_id=controller_id,
            metadata=metadata,
            effect=effect,
            label=label,
            context=context,
        )
        self._next_id += 1
        self._items.append(item)
        return item

    def pop(self) -> StackItem:
        if not self._items:
            raise IndexError("Cannot pop from an empty stack")
        return self._items.pop()

    def contains(self, stack_id: int) -> bool:
        """Return True if an item with this stack_id is still on the stack."""
        return any(item.stack_id == stack_id for item in self._items)

    def cancellable(self, scope: CancellationScope) -> tuple[StackItem, ...]:
        return tuple(item for item in self._items if scope.matches(item.metadata))

    def can_cancel(
        self,
        stack_id: int,
        scope: CancellationScope = CancellationScope.ANY_ABILITY_OR_LOOT,
    ) -> bool:
        return any(
            item.stack_id == stack_id and scope.matches(item.metadata)
            for item in self._items
        )

    def cancel(self, stack_id: int, scope: CancellationScope) -> StackItem | None:
        if self.can_cancel(stack_id, scope):
            return self.remove(stack_id)
        return None

    def remove(self, stack_id: int) -> Optional[StackItem]:
        """Remove and return the item with this stack_id; return None if not found."""
        for i, item in enumerate(self._items):
            if item.stack_id == stack_id:
                return self._items.pop(i)
        return None
