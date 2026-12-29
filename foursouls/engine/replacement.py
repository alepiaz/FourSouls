from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Generic, Protocol, TypeVar, runtime_checkable

from foursouls.engine.condition_evaluator import (
    ConditionEvaluationState,
    ConditionEvaluator,
)
from foursouls.engine.continuation import (
    ChildResult,
    Complete,
    InstructionRunner,
    InterruptionResult,
    Stop,
    StopReason,
    WaitForChild,
    WaitForDecision,
)
from foursouls.engine.controlled_effects import damage_cap
from foursouls.engine.dice import place_roll
from foursouls.engine.events import (
    CardsWouldBeDrawn,
    CardWouldBeDestroyed,
    CoinsWouldBeGained,
    CoinsWouldBeLost,
    DamageUse,
    DamageWouldBeDealt,
    Event,
    MonsterDeathWouldOccur,
    PreventionWouldBeGranted,
    TreasureWouldBeAcquired,
)
from foursouls.engine.printed_sequence import PrintedSequence
from foursouls.engine.target_resolver import TargetResolver
from foursouls.model.abilities import (
    AbilityContext,
    AbilityInstance,
    AbilityKind,
    AbilitySource,
    ModifyEventAmountEffect,
    PreventDamageOnRollEffect,
    PreventEventEffect,
)
from foursouls.model.decisions import DecisionResult, PendingDecision
from foursouls.model.effects import Effect
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import PlayerId
from foursouls.model.rolls import RollCategory
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import ReplacementOrderTarget

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.engine.stack import StackItem
    from foursouls.model.monster_in_play import MonsterInPlay


_WHOLE_DAMAGE_SHIELD = "prevent next damage instance"


@dataclass(frozen=True, slots=True)
class WholeDamageShield:
    recipient: PlayerState | MonsterInPlay


@dataclass(frozen=True, slots=True)
class LimitedDamageShield:
    """A shield that can leave some of the damage: for one instance, or the pool."""

    recipient: PlayerState | MonsterInPlay
    limit: int
    pooled: bool = False


ReplacementCandidate = (
    tuple[AbilityInstance, AbilityContext] | WholeDamageShield | LimitedDamageShield
)


def _rolled_prevention(
    candidate: ReplacementCandidate,
) -> PreventDamageOnRollEffect | None:
    if isinstance(candidate, tuple):
        effect = candidate[0].definition.effects[0]
        if isinstance(effect, PreventDamageOnRollEffect):
            return effect
    return None


def damage_recipient(
    event: DamageWouldBeDealt, game: Game
) -> PlayerState | MonsterInPlay | None:
    if event.target_player_id is not None:
        return game.state.get_player(event.target_player_id)
    zones = game.zones
    if zones is None or event.target_monster_slot is None:
        return None
    monster = zones.monster_slots.get(event.target_monster_slot)
    if monster is None or monster.card_ref != event.target_card_ref:
        return None
    return monster


def _whole_damage_shield(
    event: DamageWouldBeDealt, game: Game
) -> WholeDamageShield | None:
    recipient = damage_recipient(event, game)
    if recipient is None or not recipient.prevent_damage_instances:
        return None
    return WholeDamageShield(recipient)


def _limited_damage_shields(
    event: DamageWouldBeDealt, game: Game
) -> dict[str, LimitedDamageShield]:
    """List the capped shields and, only beside them, the pool.

    A capped shield applies once and loses what it does not use, so its place
    before or after the pool matters. Equal shields are one choice.
    """
    recipient = damage_recipient(event, game)
    if recipient is None or not recipient.capped_shields:
        return {}
    shields = {
        f"prevent up to {limit} of the next damage instance": LimitedDamageShield(
            recipient, limit
        )
        for limit in recipient.capped_shields
    }
    if pool := recipient.prevent_damage:
        shields[f"prevent the next {pool} damage"] = LimitedDamageShield(
            recipient, pool, pooled=True
        )
    return shields


def shield_candidates(
    event: DamageWouldBeDealt, game: Game
) -> dict[str, WholeDamageShield | LimitedDamageShield]:
    """List the shields by the ID that a choice of the order offers."""
    whole = _whole_damage_shield(event, game)
    return {
        **({_WHOLE_DAMAGE_SHIELD: whole} if whole is not None else {}),
        **_limited_damage_shields(event, game),
    }


class ReplacementPipelineError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class DamageReplacementResult:
    original_amount: int
    amount: int
    prevented: bool
    applied_ability_ids: tuple[str, ...]
    applied_abilities: tuple[AbilityInstance, ...] = ()
    # One for each applied ID that is not an ability, in the same order.
    shield_uses: tuple[DamageUse, ...] = ()


@dataclass(frozen=True, slots=True)
class MonsterDeathProposal:
    event: MonsterDeathWouldOccur
    amount: int = 1


@runtime_checkable
class ReplaceableDamage(Effect, Protocol):
    def damage_proposal(self) -> DamageWouldBeDealt: ...

    def commit_damage(
        self,
        ctx: GameState,
        proposal: DamageWouldBeDealt,
        replaced: DamageReplacementResult,
    ) -> None: ...


AmountProposal = (
    DamageWouldBeDealt
    | CoinsWouldBeGained
    | CoinsWouldBeLost
    | CardsWouldBeDrawn
    | TreasureWouldBeAcquired
    | CardWouldBeDestroyed
    | PreventionWouldBeGranted
    | MonsterDeathProposal
)
ProposalT = TypeVar("ProposalT", bound=AmountProposal)


def _proposal_event(proposal: AmountProposal) -> Event:
    return proposal.event if isinstance(proposal, MonsterDeathProposal) else proposal


@dataclass(slots=True)
class AmountReplacementProgress(Generic[ProposalT]):
    pipeline: ReplacementPipeline
    current: ProposalT
    remaining: set[str]
    applied: list[str]
    prevented: bool = False
    pending_prevention: tuple[AbilityInstance, int] | None = None
    applied_abilities: list[AbilityInstance] = field(default_factory=list)
    shield_uses: list[DamageUse] = field(default_factory=list)
    original_amount: int = field(init=False)

    def __post_init__(self) -> None:
        self.original_amount = self.current.amount

    def result(self) -> DamageReplacementResult:
        return DamageReplacementResult(
            original_amount=self.original_amount,
            amount=self.current.amount,
            prevented=self.prevented,
            applied_ability_ids=tuple(self.applied),
            applied_abilities=tuple(self.applied_abilities),
            shield_uses=tuple(self.shield_uses),
        )

    def candidates(self, game: Game) -> dict[str, ReplacementCandidate]:
        if self.current.amount <= 0 or self.prevented:
            return {}
        candidates: dict[str, ReplacementCandidate] = {}
        if self.remaining:
            candidates.update(
                (ability.instance_id, (ability, context))
                for ability, context in self.pipeline._matching(
                    _proposal_event(self.current), game
                )
                if ability.instance_id in self.remaining
            )
        if isinstance(self.current, DamageWouldBeDealt):
            if _WHOLE_DAMAGE_SHIELD in self.remaining:
                shield = _whole_damage_shield(self.current, game)
                if shield is not None:
                    candidates[_WHOLE_DAMAGE_SHIELD] = shield
            candidates.update(_limited_damage_shields(self.current, game))
        return candidates

    def advance_order(
        self,
        game: Game,
        context: AbilityContext,
        stack_id: int | None,
        response: InterruptionResult | None,
        owner: PlayerId,
    ) -> WaitForDecision | WaitForChild | None:
        if self.pending_prevention is not None:
            self._resume_prevention(game, response, self.pending_prevention)
        elif isinstance(response, DecisionResult) and isinstance(
            response.target, ReplacementOrderTarget
        ):
            wait = self.apply(
                self.candidates(game)[response.target.ability_instance_id],
                game,
                stack_id,
            )
            if wait is not None:
                return wait
        while candidates := self.candidates(game):
            if len(candidates) > 1:
                return WaitForDecision(
                    game.ability_engine.replacement_order_decision(
                        context,
                        owner,
                        stack_id,
                        tuple(ReplacementOrderTarget(key) for key in candidates),
                    )
                )
            wait = self.apply(next(iter(candidates.values())), game, stack_id)
            if wait is not None:
                return wait
        return None

    def _resume_prevention(
        self,
        game: Game,
        response: InterruptionResult | None,
        prevention: tuple[AbilityInstance, int],
    ) -> None:
        ability, face = prevention
        self.pending_prevention = None
        if (
            isinstance(response, ChildResult)
            and isinstance(response.outcome, Complete)
            and response.outcome.value == face
            and game.zone_identities.is_active(ability.source.zone_entry_id)
        ):
            self.current = replace(self.current, amount=0)
            self.prevented = True
            self.applied.append(ability.instance_id)
            self.applied_abilities.append(ability)
            ability.record_use(game.state.turn_number)
        elif (
            isinstance(self.current, DamageWouldBeDealt)
            and _WHOLE_DAMAGE_SHIELD not in self.applied
            and _whole_damage_shield(self.current, game) is not None
        ):
            self.remaining.add(_WHOLE_DAMAGE_SHIELD)

    def apply(
        self, candidate: ReplacementCandidate, game: Game, stack_id: int | None = None
    ) -> WaitForChild | None:
        if isinstance(candidate, WholeDamageShield):
            candidate.recipient.prevent_damage_instances -= 1
            self.remaining.remove(_WHOLE_DAMAGE_SHIELD)
            self._record_shield(
                DamageUse("whole_damage_shield", 1), _WHOLE_DAMAGE_SHIELD
            )
            self.current = replace(self.current, amount=0)
            self.prevented = True
            return None
        if isinstance(candidate, LimitedDamageShield):
            self._apply_limited_shield(candidate)
            return None
        ability, context = candidate
        self.remaining.remove(ability.instance_id)
        effect = _rolled_prevention(candidate)
        if effect is not None:
            if stack_id is None:
                raise ReplacementPipelineError(
                    "rolled damage replacement requires a stack entry"
                )
            roller = game.state.active_player_id
            roll = place_roll(
                game,
                context,
                roller=roller,
                category=RollCategory.NON_ATTACK,
                cause_stack_id=stack_id,
            )
            self.pending_prevention = (ability, effect.face)
            return WaitForChild(roll.stack_id, opens_priority=True)
        amount, self.prevented, changed = self.pipeline._apply_amount_replacement(
            ability, context, self.current.amount, game
        )
        self.current = replace(self.current, amount=amount)
        if changed:
            self.applied.append(ability.instance_id)
            self.applied_abilities.append(ability)
        return None

    def _record_shield(self, use: DamageUse, key: str | None = None) -> None:
        self.applied.append(key or use.kind)
        self.shield_uses.append(use)

    def _apply_limited_shield(self, shield: LimitedDamageShield) -> None:
        recipient, amount = shield.recipient, self.current.amount
        # A cap on each instance counts first, as it does when damage is committed.
        cap = damage_cap(recipient) if isinstance(recipient, PlayerState) else 0
        if 0 < cap < amount:
            self._record_shield(DamageUse("damage_cap", cap))
            amount = cap
        prevented = min(amount, shield.limit)
        if shield.pooled:
            recipient.prevent_damage -= prevented
            self._record_shield(DamageUse("shield", prevented))
        else:
            recipient.capped_shields.remove(shield.limit)
            self._record_shield(DamageUse("capped_shield", shield.limit))
        self.current = replace(self.current, amount=amount - prevented)

    def apply_default_order(self, game: Game) -> None:
        while candidates := self.candidates(game):
            self.apply(next(iter(candidates.values())), game)


@dataclass(frozen=True, slots=True)
class DamageReplacementSequence(PrintedSequence):
    damage: ReplaceableDamage
    progress: AmountReplacementProgress[DamageWouldBeDealt]

    @property
    def instruction_keys(self) -> tuple[str, ...]:
        return ("replace_damage",)

    def advance(self, execution, stack_id, game, *, run=None):
        def resolve(frame, key, response):
            del key
            progress = self.progress
            if not self.damage.validate(game.state):
                return Stop(StopReason.INVALID)
            owner = progress.current.target_player_id or game.state.active_player_id
            wait = progress.advance_order(
                game, frame.context, stack_id, response, owner
            )
            if wait is not None:
                return wait
            self.damage.commit_damage(game.state, progress.current, progress.result())
            return Complete(True)

        return PrintedSequence.advance(
            self, execution, stack_id, game, run=run or resolve
        )


ResourceProposal = (
    CoinsWouldBeGained
    | CoinsWouldBeLost
    | CardsWouldBeDrawn
    | CardWouldBeDestroyed
    | PreventionWouldBeGranted
)
InlineProposal = (
    CoinsWouldBeGained
    | CardsWouldBeDrawn
    | CoinsWouldBeLost
    | TreasureWouldBeAcquired
    | MonsterDeathProposal
    | CardWouldBeDestroyed
)


@dataclass(slots=True)
class InlineReplacement:
    progress: AmountReplacementProgress[InlineProposal]
    context: AbilityContext
    owner: PlayerId
    commit: Callable[[int], None]
    decision: PendingDecision | None = None

    def advance(self, game: Game, response: DecisionResult | None = None) -> None:
        wait = self.progress.advance_order(
            game, self.context, None, response, self.owner
        )
        if isinstance(wait, WaitForDecision):
            self.decision = wait.decision
            game.inline_replacement = self
            return
        game.inline_replacement = None
        self.commit(self.progress.current.amount)


def resolve_inline_amount(
    game: Game, proposal: InlineProposal, owner: PlayerId, commit: Callable[[int], None]
) -> None:
    progress = game.replacements.begin_amount(proposal, game)
    if len(progress.remaining) >= 2:
        first = next(iter(progress.candidates(game).values()), None)
        if isinstance(first, tuple):
            InlineReplacement(progress, first[1], owner, commit).advance(game)
            return
    progress.apply_default_order(game)
    commit(progress.current.amount)


@runtime_checkable
class ReplaceableResource(Effect, Protocol):
    def resource_proposal(self) -> tuple[ResourceProposal, PlayerId] | None: ...

    def commit_resource(self, ctx: GameState, amount: int) -> bool | None: ...


@runtime_checkable
class ResourceBatch(Protocol):
    def resource_effects(self, ctx: GameState) -> Iterable[ReplaceableResource]: ...


@dataclass(frozen=True, slots=True)
class ResourceReplacementSequence(PrintedSequence):
    resource: ReplaceableResource
    progress: AmountReplacementProgress[ResourceProposal]
    owner: PlayerId

    @property
    def instruction_keys(self) -> tuple[str, ...]:
        return ("replace_resource",)

    def advance(self, execution, stack_id, game, *, run=None):
        return PrintedSequence.advance(
            self,
            execution,
            stack_id,
            game,
            run=run
            or resource_replacement_runner(
                self.resource, self.progress, self.owner, game
            ),
        )


@dataclass(frozen=True, slots=True)
class ResourceBatchSequence(PrintedSequence):
    batch: ResourceBatch

    @property
    def instruction_keys(self) -> tuple[str, ...]:
        return ("replace_resource_batch",)

    def advance(self, execution, stack_id, game, *, run=None):
        return PrintedSequence.advance(
            self,
            execution,
            stack_id,
            game,
            run=run or resource_batch_runner(self.batch, game),
        )


def resource_replacement_runner(
    resource: ReplaceableResource,
    progress: AmountReplacementProgress[ResourceProposal],
    owner: PlayerId,
    game: Game,
):
    def resolve(frame, key, response):
        wait = progress.advance_order(
            game, frame.context, frame.stack_id, response, owner
        )
        if wait is not None:
            return replace(wait, resume=resolve)
        if not resource.validate(game.state):
            return Complete(False)
        return Complete(
            resource.commit_resource(game.state, progress.current.amount) is not False
        )

    return resolve


def begin_resource_replacement(
    effect: Effect, game: Game
) -> tuple[AmountReplacementProgress[ResourceProposal], PlayerId] | None:
    if not isinstance(effect, ReplaceableResource):
        return None
    operation = effect.resource_proposal()
    if operation is None:
        return None
    proposal, owner = operation
    if not game.event_dispatcher.subscriptions_for(type(proposal)):
        return None
    progress = game.replacements.begin_amount(proposal, game)
    if len(progress.remaining) >= 2 and progress.candidates(game):
        return progress, owner
    return None


def resource_batch_runner(batch: ResourceBatch, game: Game) -> InstructionRunner:
    resources = iter(batch.resource_effects(game.state))
    pending: InstructionRunner | None = None

    def advance(frame, key, response):
        nonlocal pending
        if pending is not None:
            outcome = pending(frame, key, response)
            if isinstance(outcome, WaitForDecision):
                return replace(outcome, resume=advance)
            pending = None
        for resource in resources:
            ordered = begin_resource_replacement(resource, game)
            if ordered is None:
                resource.apply(game.state)
                continue
            progress, owner = ordered
            pending = resource_replacement_runner(resource, progress, owner, game)
            outcome = pending(frame, key, None)
            if isinstance(outcome, WaitForDecision):
                return replace(outcome, resume=advance)
            pending = None
        return Complete(True)

    return advance


def _needs_damage_sequence(
    candidates: dict[str, ReplacementCandidate], remaining: int
) -> bool:
    return bool(candidates) and (
        remaining >= 2
        or any(_rolled_prevention(candidate) for candidate in candidates.values())
    )


def _order_context(
    candidates: dict[str, ReplacementCandidate],
    item: StackItem,
    proposal: DamageWouldBeDealt,
    game: Game,
) -> AbilityContext | None:
    """Take the context of an ability, or a card of the damage for shields alone.

    An attack that hits has no source card, so its context names the monster hit.
    """
    for candidate in candidates.values():
        if isinstance(candidate, tuple):
            return candidate[1]
    source = (
        item.metadata.source_ref or proposal.source_card_ref or proposal.target_card_ref
    )
    if source is None or not _limited_damage_shields(proposal, game):
        return None
    return AbilityContext(
        "damage_shields",
        AbilitySource(source, "damage", "damage_shields"),
        item.controller_id,
        ability_id="damage_shields",
        active_player_id=game.state.active_player_id,
    )


def prepare_damage_resolution(item: StackItem, game: Game) -> StackItem:
    if item.metadata.kind not in (StackKind.COMBAT_DAMAGE, StackKind.ABILITY_DAMAGE):
        return item
    damage = item.effect
    if not isinstance(damage, ReplaceableDamage) or not damage.validate(game.state):
        return item
    proposal = damage.damage_proposal()
    shields = _limited_damage_shields(proposal, game)
    if not shields and not game.event_dispatcher.subscriptions_for(DamageWouldBeDealt):
        return item
    progress = game.replacements.begin_damage(proposal, game)
    candidates = progress.candidates(game)
    possible = len(progress.remaining) + len(shields)
    if not _needs_damage_sequence(candidates, possible):
        return item
    first = _order_context(candidates, item, proposal, game)
    if first is None:
        return item
    game.log.append(proposal)
    context = replace(first, controller_id=item.controller_id)
    return replace(
        item,
        context=context,
        effect=DamageReplacementSequence((), damage, progress),
    )


class ReplacementPipeline:
    def __init__(
        self,
        condition_evaluator: ConditionEvaluator | None = None,
    ) -> None:
        self.condition_evaluator = condition_evaluator or ConditionEvaluator()

    def apply_coin_gain(self, event: CoinsWouldBeGained, game) -> int:
        return self.apply_amount(event, game).amount

    def apply_damage(self, event: DamageWouldBeDealt, game) -> DamageReplacementResult:
        return self.apply_amount(event, game)

    def applicable_damage_replacements(
        self, event: DamageWouldBeDealt, game: Game
    ) -> tuple[AbilityInstance, ...]:
        """List replacement abilities matching a proposal without changing state."""
        return tuple(ability for ability, _ in self._matching(event, game, sync=False))

    def begin_damage(
        self, event: DamageWouldBeDealt, game: Game
    ) -> AmountReplacementProgress[DamageWouldBeDealt]:
        progress = self.begin_amount(event, game)
        if _whole_damage_shield(event, game) is not None:
            progress.remaining.add(_WHOLE_DAMAGE_SHIELD)
        return progress

    def begin_amount(
        self, event: ProposalT, game: Game
    ) -> AmountReplacementProgress[ProposalT]:
        game.sync_monster_abilities()
        remaining = {
            entry.ability.instance_id
            for entry in game.event_dispatcher.subscriptions_for(
                type(_proposal_event(event))
            )
            if entry.ability.definition.kind is AbilityKind.REPLACEMENT
        }
        return AmountReplacementProgress(self, event, remaining, [])

    def _apply_amount_replacement(self, ability, context, amount: int, game):
        context = self._resolve_targets(ability, context, game)
        changed = prevented = False
        for definition in ability.definition.effects:
            if isinstance(definition, ModifyEventAmountEffect):
                if isinstance(context.triggering_event, MonsterDeathWouldOccur):
                    raise ReplacementPipelineError(
                        "monster-death replacement cannot modify an amount"
                    )
                amount = max(0, amount + definition.delta)
                changed = True
            elif isinstance(definition, PreventEventEffect):
                amount = 0
                prevented = changed = True
            else:
                effect = game.ability_engine.effect_registry.build(
                    definition, context, game
                )
                if effect.validate(game.state):
                    effect.apply(game.state)
                    changed = True
        if changed:
            ability.record_use(game.state.turn_number)
        return amount, prevented, changed

    def apply_amount(
        self, event: AmountProposal, game: Game
    ) -> DamageReplacementResult:
        progress = (
            self.begin_damage(event, game)
            if isinstance(event, DamageWouldBeDealt)
            else self.begin_amount(event, game)
        )
        progress.apply_default_order(game)
        return progress.result()

    def has_registered_replacement(self, event: Event, game: Game) -> bool:
        """Check registered replacements without applying effects or recording usage."""
        return next(self._matching(event, game, sync=False), None) is not None

    def _matching(self, event: Event, game, *, sync: bool = True):
        if sync:
            game.sync_monster_abilities()
        subscriptions = game.event_dispatcher.subscriptions_for(type(event))
        contexts = game.capture_event_contexts(event)
        state = ConditionEvaluationState.of(game)

        for subscription, context in zip(
            subscriptions,
            contexts,
            strict=True,
        ):
            ability = subscription.ability
            if ability.definition.kind is not AbilityKind.REPLACEMENT:
                continue
            if not ability.can_use(game.state.turn_number):
                continue
            if self.condition_evaluator.matches(ability, context, state):
                yield ability, context

    @staticmethod
    def _resolve_targets(ability, context, game):
        resolver = TargetResolver(game.zone_identities)
        for selector in ability.definition.targets:
            resolution = resolver.resolve(
                selector,
                context,
                game,
            )
            if resolution.requires_choice:
                raise ReplacementPipelineError(
                    "replacement effects cannot pause for a target choice"
                )
            context = replace(
                context,
                selected_targets=(context.selected_targets + resolution.selected),
            )
        return context
