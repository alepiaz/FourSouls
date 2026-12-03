"""Bounded resolution driver for one root stack entry and its child operations."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum

from foursouls.engine.priority import PrioritySnapshot
from foursouls.engine.stack import StackItem
from foursouls.model.abilities import AbilityContext
from foursouls.model.decisions import (
    BindingStage,
    DecisionOutcome,
    DecisionResult,
    PendingDecision,
)
from foursouls.model.stack_metadata import StackMetadata
from foursouls.model.target import AnyTarget


class ExecutionStatus(StrEnum):
    READY = "ready"
    RUNNING = "running"
    WAITING_DECISION = "waiting_decision"
    WAITING_CHILD = "waiting_child"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StopReason(StrEnum):
    INVALID = "invalid"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Complete:
    value: int | str | None = None
    bound_targets: tuple[AnyTarget, ...] = ()


@dataclass(frozen=True, slots=True)
class Stop:
    reason: StopReason


@dataclass(frozen=True, slots=True)
class WaitForDecision:
    decision: PendingDecision
    resume: InstructionRunner | None = None


@dataclass(frozen=True, slots=True)
class WaitForChild:
    stack_id: int
    opens_priority: bool


InstructionOutcome = Complete | Stop | WaitForDecision | WaitForChild


@dataclass(frozen=True, slots=True)
class ChildResult:
    stack_id: int
    parent_stack_id: int
    outcome: Complete | Stop


InterruptionResult = DecisionResult | ChildResult


@dataclass(frozen=True, slots=True)
class ReceivedResult:
    cursor: int
    result: InterruptionResult


@dataclass(frozen=True, slots=True)
class ExecutionFrame:
    # An entry resolves at most once, so its existing stack identity is also its frame ID.
    stack_id: int
    parent_stack_id: int | None
    metadata: StackMetadata
    context: AbilityContext
    instructions: tuple[str, ...]
    priority: PrioritySnapshot
    cursor: int = 0
    status: ExecutionStatus = ExecutionStatus.READY
    completed: tuple[Complete, ...] = ()
    received: tuple[ReceivedResult, ...] = ()
    waiting: WaitForDecision | WaitForChild | None = None
    resume_input: InterruptionResult | None = None
    outcome: Complete | Stop | None = None


InstructionRunner = Callable[
    [ExecutionFrame, str, InterruptionResult | None], InstructionOutcome
]


class ContinuationError(ValueError):
    pass


class Continuation:
    """Referee-owned coordinator. Dispatch is transient and advances one active chain."""

    def __init__(
        self,
        item: StackItem,
        instructions: tuple[str, ...],
        priority: PrioritySnapshot,
    ) -> None:
        frame = self._new_frame(item, instructions, priority, parent=None)
        self._frames = {frame.stack_id: frame}
        self._running = False
        self._decision_ids: set[int] = set()
        self._resumptions: dict[int, InstructionRunner | None] = {}

    @staticmethod
    def _new_frame(
        item: StackItem,
        instructions: tuple[str, ...],
        priority: PrioritySnapshot,
        parent: ExecutionFrame | None,
    ) -> ExecutionFrame:
        if not instructions or any(
            not isinstance(key, str) or not key for key in instructions
        ):
            raise ContinuationError(
                "execution requires a nonempty sequence of instruction keys"
            )
        context = item.context
        if context is None and parent is not None:
            context = parent.context
        if context is None:
            raise ContinuationError(
                "root execution requires a captured ability context"
            )
        if item.context is not None and context.controller_id != item.controller_id:
            raise ContinuationError(
                "stack entry and captured context disagree on the controller"
            )
        return ExecutionFrame(
            item.stack_id,
            parent.stack_id if parent else None,
            item.metadata,
            context,
            tuple(instructions),
            priority,
        )

    def frame(self, stack_id: int) -> ExecutionFrame:
        try:
            return self._frames[stack_id]
        except KeyError:
            raise ContinuationError("unknown execution entry") from None

    def frames(self) -> tuple[ExecutionFrame, ...]:
        return tuple(self._frames.values())

    def _require_idle(self) -> None:
        if self._running:
            raise ContinuationError("reentrant continuation operation")

    def start_child(
        self,
        parent_id: int,
        item: StackItem,
        instructions: tuple[str, ...],
        priority: PrioritySnapshot,
    ) -> ExecutionFrame:
        self._require_idle()
        parent = self.frame(parent_id)
        wait = parent.waiting
        if (
            not isinstance(wait, WaitForChild)
            or wait.stack_id != item.stack_id
            or item.stack_id in self._frames
        ):
            raise ContinuationError(
                "child entry does not match an unstarted interruption"
            )
        child = self._new_frame(item, instructions, priority, parent)
        self._frames[child.stack_id] = child
        return child

    def receive_child(self, parent_id: int, child_id: int) -> ExecutionFrame:
        self._require_idle()
        parent = self.frame(parent_id)
        child = self._frames.get(child_id)
        if (
            not isinstance(parent.waiting, WaitForChild)
            or parent.waiting.stack_id != child_id
            or child is None
            or child.parent_stack_id != parent_id
            or child.outcome is None
        ):
            raise ContinuationError("no matching completed child")
        return self._receive(parent, ChildResult(child_id, parent_id, child.outcome))

    def receive_decision(self, stack_id: int, result: DecisionResult) -> ExecutionFrame:
        """Accept a trusted referee result after authorization and live legality checks."""
        self._require_idle()
        frame = self.frame(stack_id)
        if not isinstance(frame.waiting, WaitForDecision):
            raise ContinuationError("execution is not waiting for a decision")
        decision = frame.waiting.decision
        if (
            result.decision_id != decision.decision_id
            or result.owner_id != decision.owner_id
        ):
            raise ContinuationError(
                "decision result belongs to a different interruption"
            )
        if not isinstance(result.outcome, DecisionOutcome):
            raise ContinuationError("decision result requires a typed outcome")
        match result.outcome:
            case DecisionOutcome.SELECTED:
                valid = result.target in decision.candidates
            case DecisionOutcome.DECLINED:
                valid = decision.optional and result.target is None
            case DecisionOutcome.NO_ELIGIBLE_TARGET:
                valid = not decision.candidates and result.target is None
            case _:
                valid = False
        if not valid:
            raise ContinuationError(
                "decision result is incompatible with the pending choice"
            )
        return self._receive(frame, result)

    def _receive(
        self, frame: ExecutionFrame, result: InterruptionResult
    ) -> ExecutionFrame:
        updated = replace(
            frame,
            status=ExecutionStatus.READY,
            waiting=None,
            resume_input=result,
            received=frame.received + (ReceivedResult(frame.cursor, result),),
        )
        self._frames[frame.stack_id] = updated
        return updated

    def advance(self, stack_id: int, run: InstructionRunner) -> ExecutionFrame:
        """Run to the next interruption or terminal outcome in at most N dispatches."""
        self._require_idle()
        frame = self.frame(stack_id)
        if frame.status is not ExecutionStatus.READY:
            raise ContinuationError("only ready execution can advance")
        self._running = True
        try:
            for key in frame.instructions[frame.cursor :]:
                frame = replace(frame, status=ExecutionStatus.RUNNING)
                self._frames[stack_id] = frame
                dispatch = self._resumptions.pop(stack_id, None) or run
                frame = self._apply(frame, dispatch(frame, key, frame.resume_input))
                self._frames[stack_id] = frame
                if frame.status is not ExecutionStatus.READY:
                    return frame
            raise ContinuationError(
                "execution exhausted its instructions without completing"
            )
        except Exception:
            # The adapter may already have changed gameplay state. Never retry that dispatch.
            self._frames[stack_id] = replace(
                frame,
                status=ExecutionStatus.FAILED,
                resume_input=None,
                outcome=Stop(StopReason.FAILED),
            )
            raise
        finally:
            self._running = False

    def _apply(
        self, frame: ExecutionFrame, outcome: InstructionOutcome
    ) -> ExecutionFrame:
        frame = replace(frame, resume_input=None)
        if isinstance(outcome, Complete):
            if outcome.value is not None and not isinstance(outcome.value, (int, str)):
                raise ContinuationError(
                    "instruction result must be an integer, string or None"
                )
            cursor = frame.cursor + 1
            finished = cursor == len(frame.instructions)
            return replace(
                frame,
                cursor=cursor,
                completed=frame.completed + (outcome,),
                status=ExecutionStatus.COMPLETED if finished else ExecutionStatus.READY,
                outcome=outcome if finished else None,
            )
        if isinstance(outcome, Stop) and isinstance(outcome.reason, StopReason):
            return replace(
                frame,
                outcome=outcome,
                status=ExecutionStatus.CANCELLED
                if outcome.reason is StopReason.CANCELLED
                else ExecutionStatus.FAILED,
            )
        if isinstance(outcome, WaitForDecision):
            decision = outcome.decision
            expected_context = replace(
                frame.context, decision_owner_id=decision.owner_id
            )
            if (
                decision.stage is not BindingStage.RESOLUTION
                or decision.stack_id != frame.stack_id
                or decision.trigger_id is not None
                or decision.context != expected_context
                or decision.decision_id in self._decision_ids
                or any(
                    result.decision_id == decision.decision_id
                    for result in frame.context.decision_results
                )
            ):
                raise ContinuationError("invalid or reused resolution decision")
            self._decision_ids.add(decision.decision_id)
            self._resumptions[frame.stack_id] = outcome.resume
            return replace(
                frame,
                status=ExecutionStatus.WAITING_DECISION,
                waiting=WaitForDecision(decision),
            )
        if isinstance(outcome, WaitForChild):
            if (
                type(outcome.stack_id) is not int
                or outcome.stack_id <= frame.stack_id
                or outcome.stack_id in self._frames
                or type(outcome.opens_priority) is not bool
            ):
                raise ContinuationError("child requires a fresh stack entry")
            return replace(frame, status=ExecutionStatus.WAITING_CHILD, waiting=outcome)
        raise ContinuationError("instruction returned no valid progress outcome")
