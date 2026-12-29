from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Optional, TypeVar, cast

from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY
from foursouls.cards.loot import item_abilities
from foursouls.cards.monsters import get_soul_value
from foursouls.engine.ability_engine import AbilityEngine
from foursouls.engine.conservation import PhysicalCardManifest
from foursouls.engine.continuation import (
    Continuation,
    ExecutionFrame,
    ExecutionStatus,
    Stop,
    StopReason,
    WaitForChild,
    WaitForDecision,
)
from foursouls.engine.controlled_effects import reconcile_player_max_hp
from foursouls.engine.dice import DiceSequence, pending_dice
from foursouls.engine.duration import DurationManager
from foursouls.engine.event_dispatcher import EventDispatcher
from foursouls.engine.events import (
    AllPlayersPassed,
    AttackDeclared,
    DecisionCompleted,
    EffectFizzled,
    Event,
    GameSetupCompleted,
    GameWon,
    ItemGiven,
    PriorityPassed,
    SoulGranted,
    StackItemPushed,
    StackItemResolved,
)
from foursouls.engine.game_zones import GameZones
from foursouls.engine.log import EventLog
from foursouls.engine.printed_sequence import PrintedSequence
from foursouls.engine.priority import PriorityManager
from foursouls.engine.replacement import (
    DamageReplacementSequence,
    InlineReplacement,
    ReplacementPipeline,
    prepare_damage_resolution,
)
from foursouls.engine.rng import RNG
from foursouls.engine.stack import Stack, StackItem
from foursouls.engine.zone_identity import ZoneIdentityRegistry
from foursouls.model.abilities import AbilityContext, AbilitySource
from foursouls.model.combat_state import CombatState
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    BuyShop,
    BuyTreasureDeck,
    ChooseTarget,
    Command,
    DeclareAttack,
    DeclarePurchase,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.decisions import (
    BindingStage,
    DecisionKind,
    DecisionOutcome,
    DecisionResult,
    PendingDecision,
)
from foursouls.model.effects import Effect
from foursouls.model.game_state import GameState
from foursouls.model.refs import CardId, CardRef, PlayerId
from foursouls.model.rolls import RollView
from foursouls.model.stack_metadata import StackKind, StackMetadata
from foursouls.model.target import (
    AnyTarget,
    CharacterTarget,
    HandCardTarget,
    ItemTarget,
    MonsterTarget,
    SoulTarget,
)
from foursouls.rulesets.base_rules import BaseRuleset
from foursouls.rulesets.common.combat import (
    SOULS_TO_WIN,
    CombatHitDamageEffect,
    MonsterDeathFrame,
    PlayerDeathFrame,
    advance_death_frames,
    enter_combat,
    place_revealed_monster,
    queue_pending_monster_deaths,
    queue_player_deaths,
    reveal_deck_attack,
    service_pending_monster_refills,
)
from foursouls.rulesets.common.curses import register_curse
from foursouls.rulesets.common.effects import (
    CombatMissDamageEffect,
    EventCardEffect,
    PlayLootEffect,
)
from foursouls.rulesets.common.item_payment import ItemPayment, answer_item_payment
from foursouls.rulesets.common.items import on_activate_item
from foursouls.rulesets.common.loot import on_play_loot
from foursouls.rulesets.common.resources import prepare_resource_resolution
from foursouls.rulesets.common.shop import on_purchase, service_pending_shop_refills
from foursouls.rulesets.common.turn import (
    declare_end_turn,
    discard_excess_loot,
    enter_start_phase,
    finish_active_death_cleanup,
    on_activate_character_ability,
    on_all_passed_empty_stack,
)

if TYPE_CHECKING:
    from foursouls.engine.observation import Observation


PlayCardTarget = TypeVar("PlayCardTarget", CharacterTarget, ItemTarget, SoulTarget)

MAX_AUTOMATIC_SEQUENCE_TRANSITIONS = 256


def soul_value(card_id: CardId | None) -> int:
    """Return how many souls a card counts for in the soul area of a player."""
    bonus = BONUS_SOUL_REGISTRY.get(card_id) if card_id is not None else None
    return bonus.soul_value if bonus is not None else get_soul_value(card_id)


@dataclass(slots=True)
class StepResult:
    """
    The value returned by Game.step().

    Carries the tuple of events emitted during that command.  The extra
    wrapper leaves room to add warnings, illegal-reason metadata, or
    timing info without changing the call-site signature later.
    """

    events: tuple[Event, ...]


@dataclass(slots=True)
class ResolvingSequence:
    execution: Continuation
    chain: list[StackItem]
    queued_child: StackItem | None = None

    @property
    def current(self) -> StackItem:
        return self.chain[-1]


@dataclass(slots=True)
class Game:
    state: GameState
    ruleset: BaseRuleset = field(default_factory=BaseRuleset)

    zones: Optional[GameZones] = None
    combat: Optional[CombatState] = None
    game_over: bool = False
    pending_deck_attack: Optional[CardRef] = None
    pending_monster_refills: set[int] = field(default_factory=set, init=False)
    pending_shop_refills: set[int] = field(default_factory=set, init=False)
    rng: RNG = field(default_factory=RNG)
    stack: Stack = field(default_factory=Stack)
    priority: PriorityManager = field(init=False)
    _applying_command: bool = field(default=False, init=False)
    setup_completion: GameSetupCompleted | None = field(default=None, init=False)
    start_loot_pending: bool = field(default=False, init=False)
    end_declared: bool = field(default=False, init=False)
    attack_declared: bool = field(default=False, init=False)
    attack_target_pending: bool = field(default=False, init=False)
    purchase_declared: bool = field(default=False, init=False)
    purchase_choice_pending: bool = field(default=False, init=False)
    end_cleanup_pending: bool = field(default=False, init=False)
    hand_limit_choice: PendingDecision | None = field(default=None, init=False)
    active_death_cleanup_pending: bool = field(default=False, init=False)
    death_frames: list[MonsterDeathFrame | PlayerDeathFrame] = field(
        default_factory=list, init=False
    )
    _sequences: list[ResolvingSequence] = field(default_factory=list, init=False)
    item_payment: ItemPayment | None = field(default=None, init=False)
    inline_replacement: InlineReplacement | None = field(default=None, init=False)
    roll_priority: PlayerId | None = field(default=None, init=False)
    log: EventLog = field(default_factory=EventLog)
    event_dispatcher: EventDispatcher = field(default_factory=EventDispatcher)
    ability_engine: AbilityEngine = field(default_factory=AbilityEngine)
    replacements: ReplacementPipeline = field(default_factory=ReplacementPipeline)
    zone_identities: ZoneIdentityRegistry = field(default_factory=ZoneIdentityRegistry)
    durations: DurationManager = field(default_factory=DurationManager)
    # Opt-in for deliberately incomplete test fixtures, not production profiles.
    allow_synthetic_cards: bool = field(default=False, kw_only=True)
    physical_manifest: Optional[PhysicalCardManifest] = field(
        default=None, kw_only=True
    )

    def __post_init__(self) -> None:
        if not self.state.turn_order:
            raise ValueError("Game requires at least one player in turn_order")
        if self.state.active_player_id not in self.state.turn_order:
            raise ValueError(
                f"active_player_id {self.state.active_player_id!r} is not in turn_order"
            )
        self.priority = PriorityManager(self.state.turn_order)
        self.priority.reset_to(self.state.active_player_id)
        for player_id in self.state.turn_order:
            player = self.state.get_player(player_id)
            if player.character is not None:
                ref = player.character.card_ref
                self.register_play_card("character", CharacterTarget(player_id, ref))
            for item in player.items:
                self.register_play_card("item", ItemTarget(player_id, item.card_ref))
            for ref in player.souls:
                self.register_play_card("soul", SoulTarget(player_id, ref))
            for ref in player.curses:
                register_curse(self, player_id, ref)

    def register_play_card(self, zone: str, target: PlayCardTarget) -> PlayCardTarget:
        source = self.zone_identities.active_source(target.card_ref, zone=zone)
        if source is None:
            source = self.zone_identities.enter(
                target.card_ref, zone=zone, target=target
            )
            card_id = target.card_ref.card_id
            if isinstance(target, ItemTarget) and card_id is not None:
                self._register_item_source(source, target, card_id)
                reconcile_player_max_hp(self.state.get_player(target.player_id))
        bound = replace(target, zone_entry_id=source.zone_entry_id)
        if self.zone_identities.resolve(source.zone_entry_id) != bound:
            raise ValueError(
                "registered card location differs from its current controller"
            )
        return bound

    def _register_item_source(
        self, source: AbilitySource, target: ItemTarget, card_id: CardId
    ) -> None:
        from foursouls.cards.treasures import TREASURE_REGISTRY

        definition = TREASURE_REGISTRY.get(card_id)
        if definition is not None and definition.eternal:
            for item in self.state.get_player(target.player_id).items:
                if item.card_ref == target.card_ref:
                    item.eternal = True
                    break
        self.event_dispatcher.register_source(
            source, item_abilities(card_id), target.player_id
        )

    def rebind_item(self, target: ItemTarget, recipient: PlayerId) -> str:
        """Register the new controller while preserving the item's ability usage."""
        if target.zone_entry_id is None:
            raise ValueError("control transfer requires a bound item")
        before = self.event_dispatcher.source_abilities(target.zone_entry_id)
        history = self.zone_identities.item_control_history(target.zone_entry_id)
        self.retire_play_card(target.card_ref, "item")
        rebound = self.register_play_card(
            "item", ItemTarget(recipient, target.card_ref)
        )
        if rebound.zone_entry_id is None:
            raise RuntimeError("registered item lacks a zone entry")
        self.zone_identities.bind_item_control_history(rebound.zone_entry_id, history)
        for ability_id, ability in self.event_dispatcher.source_abilities(
            rebound.zone_entry_id
        ).items():
            old = before[ability_id]
            ability.uses = old.uses
            ability.last_used_turn = old.last_used_turn
        return rebound.zone_entry_id

    def retire_play_card(self, card_ref: CardRef, zone: str) -> None:
        source = self.zone_identities.active_source(card_ref, zone=zone)
        if source is not None:
            self.leave_zone_entry(source.zone_entry_id)

    def monster_target(self, slot_index: int) -> MonsterTarget:
        monster = self.zones.monster_slots.get(slot_index)
        if monster.zone_entry_id is None:
            # Low-level fixtures may populate slots directly.
            from foursouls.rulesets.common.combat import register_monster_abilities

            register_monster_abilities(self, slot_index, monster)
        return MonsterTarget(slot_index, monster.card_ref, monster.zone_entry_id)

    def assert_card_conservation(self) -> None:
        """Check the optional real-profile manifest at a stable boundary."""
        if self.physical_manifest is not None:
            self.physical_manifest.assert_game(self)

    def _player_death_frame(self) -> PlayerDeathFrame | None:
        frame = self.death_frames[-1] if self.death_frames else None
        return frame if isinstance(frame, PlayerDeathFrame) else None

    def _rule_choice(self) -> PendingDecision | None:
        """The choice that a rule, and not an ability, is waiting for."""
        death = self._player_death_frame()
        if death is not None and death.decision is not None:
            return death.decision
        return self.hand_limit_choice

    @property
    def pending_decision(self) -> PendingDecision | None:
        if self.game_over:
            return None
        if self.item_payment is not None:
            return self.item_payment.decision
        if self.inline_replacement is not None:
            return self.inline_replacement.decision
        if self._sequences:
            sequence = self._sequences[-1]
            wait = sequence.execution.frame(sequence.current.stack_id).waiting
            if isinstance(wait, WaitForDecision):
                return wait.decision
        rule_choice = self._rule_choice()
        if rule_choice is not None:
            return rule_choice
        queue = self.ability_engine.trigger_queue
        pending = queue.peek()
        return queue.order_choice or (pending.choice if pending is not None else None)

    @property
    def acting_seat(self) -> PlayerId:
        """Seat the trusted host should ask for the next command."""
        decision = self.pending_decision
        return decision.owner_id if decision is not None else self.priority.current()

    def legal_commands(self, *, actor: PlayerId | None = None) -> list[Command]:
        if actor is not None and actor != self.acting_seat:
            return []
        decision = self.pending_decision
        if decision is not None:
            return list(self.ability_engine.decision_commands(decision, self))
        return self.ruleset.legal_commands(self)

    def get_legal_actions(self, *, actor: PlayerId | None = None) -> list:
        """Return legal actions enriched with display context. See engine.actions."""
        from foursouls.engine.actions import get_legal_actions

        return get_legal_actions(self, actor=actor)

    def observe(
        self, viewer: PlayerId, *, events: Sequence[Event] | None = None
    ) -> Observation:
        from foursouls.engine.observation import observe

        return observe(self, viewer, events=events)

    def pass_if_forced(self) -> StepResult | None:
        """Advance one pass at a stable public boundary."""
        actor = self.acting_seat
        if self.game_over or self.pending_decision is not None:
            return None
        command = PassPriority()
        if self.legal_commands(actor=actor) != [command]:
            return None
        return self.step(command, actor=actor)

    def sync_monster_abilities(self) -> None:
        """Ensure every currently face-up monster has a live zone identity."""
        if self.zones is None:
            return
        from foursouls.rulesets.common.combat import register_monster_abilities

        for slot_index in self.zones.monster_slots.filled_indices():
            monster = self.zones.monster_slots.get(slot_index)
            if monster is not None:
                register_monster_abilities(self, slot_index, monster)

    def capture_event_contexts(self, event: Event) -> tuple[AbilityContext, ...]:
        contexts = self.event_dispatcher.dispatch(
            event,
            active_player_id=self.state.active_player_id,
            priority_holder_id=self.priority.current(),
        )
        captured = []
        for context in contexts:
            target = self.zone_identities.resolve(context.source.zone_entry_id)
            source_controller = (
                target.player_id
                if isinstance(target, (ItemTarget, CharacterTarget, SoulTarget))
                else None
            )
            captured.append(
                replace(
                    context,
                    source_target=target,
                    source_controller_id=source_controller,
                    controller_id=source_controller or context.controller_id,
                )
            )
        return tuple(captured)

    def capture_activation(
        self,
        source: AbilitySource,
        *,
        controller: PlayerId,
        target: ItemTarget | CharacterTarget,
        selected_target: AnyTarget | None = None,
        beneficiary: PlayerId | None = None,
        ability_id: str = "tap",
    ) -> AbilityContext:
        return AbilityContext(
            ability_instance_id=f"{source.zone_entry_id}:{ability_id}",
            source=source,
            controller_id=controller,
            ability_id=ability_id,
            active_player_id=self.state.active_player_id,
            priority_holder_id=self.priority.current(),
            source_controller_id=controller,
            payer_id=controller,
            beneficiary_id=beneficiary,
            selected_targets=(selected_target,) if selected_target is not None else (),
            source_target=target,
        )

    def emit(self, event: Event) -> tuple[AbilityContext, ...]:
        """Record an event and enqueue matching abilities exactly once."""
        return self.emit_simultaneous((event,))

    def emit_simultaneous(
        self, events: tuple[Event, ...]
    ) -> tuple[AbilityContext, ...]:
        """Log each event and group their simultaneous triggers together."""
        self.sync_monster_abilities()
        self.log.extend(events)
        recipients = tuple(
            event.recipient_id for event in events if isinstance(event, ItemGiven)
        )
        if recipients:
            from foursouls.rulesets.common.bonus_souls import (
                claim_bonus_souls_for_seats,
            )

            claim_bonus_souls_for_seats(self, recipients)
        return self.ability_engine.observe(events, self)

    def activate_next_trigger(self) -> bool:
        """Place queued triggers before priority, pausing for mandatory choices."""
        placed = False
        while (
            self.ability_engine.resolve_next(
                self, allow_choice=not self._applying_command
            )
            is not None
        ):
            placed = True
        return placed

    def resolve_setup_triggers(self) -> None:
        """Resolve setup entries without priority and stop for required decisions."""
        completion = self.setup_completion
        if completion is None:
            raise RuntimeError("setup is not pending")
        for _ in range(MAX_AUTOMATIC_SEQUENCE_TRANSITIONS):
            if self.pending_decision is not None:
                return
            self.activate_next_trigger()
            if self.pending_decision is not None:
                return
            if self.stack.empty():
                self._finish_setup(completion)
                return
            self._resolve_stack_item(self.stack.pop())
            if self.game_over:
                return
        raise RuntimeError("too many automatic setup transitions")

    def _finish_setup(self, completion: GameSetupCompleted) -> None:
        self._record_setup_completion(completion)
        self.check_soul_victory()
        if not self.game_over:
            enter_start_phase(self)

    def _record_setup_completion(self, completion: GameSetupCompleted) -> None:
        self.log.append(completion)
        self.setup_completion = None

    def leave_zone_entry(self, zone_entry_id: str) -> bool:
        """Remove all runtime state tied to one card-zone incarnation."""
        if not self.zone_identities.is_active(zone_entry_id):
            return False
        target = self.zone_identities.resolve(zone_entry_id)
        self.event_dispatcher.unsubscribe_zone_entry(zone_entry_id)
        self.durations.expire_zone_entry(zone_entry_id)
        left = self.zone_identities.leave(zone_entry_id)
        if isinstance(target, ItemTarget):
            reconcile_player_max_hp(self.state.get_player(target.player_id))
        return left

    def push_to_stack(
        self,
        *,
        controller_id: PlayerId,
        metadata: StackMetadata,
        effect: Effect | PrintedSequence,
        label: str = "",
        context: AbilityContext | None = None,
    ) -> StackItem:
        item = self.stack.push(
            controller_id=controller_id,
            metadata=metadata,
            effect=effect,
            label=label,
            context=context,
        )
        self.log.append(
            StackItemPushed(
                stack_id=item.stack_id,
                controller_id=item.controller_id,
                label=item.label,
            )
        )
        if metadata.kind is not StackKind.SYSTEM or not self._sequences:
            player_placed = metadata.kind in (
                StackKind.LOOT_PLAY,
                StackKind.ACTIVATED_ABILITY,
                StackKind.DIE_ROLL,
            )
            self.priority.reset_to(
                controller_id if player_placed else self.state.active_player_id
            )
        return item

    def step(self, command: Command, *, actor: PlayerId | None = None) -> StepResult:
        """
        Apply a command from a seat supplied by the trusted adapter.

        Decision responses require an explicit actor. In-process callers may
        omit it for ordinary commands on behalf of the current priority holder.

        - PassPriority: record the pass; if all players have now passed:
            - stack not empty → resolve ONE item, reset priority.
            - stack empty     → emit AllPlayersPassed, run phase hook, reset priority.
        - EndTurn: run end-of-turn cleanup, advance active player, enter START phase.
        """
        if self._applying_command:
            raise ValueError("reentrant game command")
        # The host supplies the seat from its session. Legacy ordinary commands
        # are accepted from trusted in-process callers that already own priority.
        is_response = isinstance(command, (ChooseTarget, DeclineDecision))
        if (is_response and actor is None) or (
            actor is not None and actor != self.acting_seat
        ):
            raise ValueError("command requires the authorized acting seat")
        if is_response:
            assert actor is not None
            self._answer_decision(command, actor)
            return self._complete_command()

        legal = self.legal_commands()
        if isinstance(command, (ActivateItem, PlayLoot)) and isinstance(
            command.target, MonsterTarget
        ):
            if command.target.zone_entry_id is None:
                # Slot-only callers request the current occupant at submission.
                # A previously offered, bound command never rebinds.
                for option in legal:
                    if (
                        type(option) is type(command)
                        and isinstance(option.target, MonsterTarget)
                        and option.target.slot_index == command.target.slot_index
                        and replace(option, target=command.target) == command
                    ):
                        command = option
                        break
        if command not in legal:
            raise ValueError(f"Illegal command: {command}")

        self.log.clear()
        self._applying_command = True
        try:
            self._apply_command(command)
        finally:
            self._applying_command = False

        return self._complete_command()

    def _answer_decision(
        self, command: ChooseTarget | DeclineDecision, actor: PlayerId
    ) -> None:
        decision = self.pending_decision
        if decision is None:
            raise ValueError(f"Illegal decision response: {command}")
        if self.item_payment is not None:
            self._applying_command = True
            try:
                answer_item_payment(self, self.item_payment, command, actor)
            finally:
                self._applying_command = False
        elif decision.stage is BindingStage.RESOLUTION:
            self._answer_resolution_decision(decision, command, actor)
        else:
            self.ability_engine.answer(command, actor, self)

    def _answer_resolution_decision(
        self,
        decision: PendingDecision,
        command: ChooseTarget | DeclineDecision,
        actor: PlayerId,
    ) -> None:
        result = self.ability_engine.validate_decision_response(
            decision, command, actor, self
        )
        self._applying_command = True
        try:
            if self.inline_replacement is not None:
                self.log.clear()
                self.log.append(DecisionCompleted(result))
                self.inline_replacement.advance(self, result)
            elif decision.kind is DecisionKind.DEATH_PENALTY:
                frame = self._player_death_frame()
                if frame is None or not isinstance(
                    result.target, (ItemTarget, HandCardTarget)
                ):
                    raise ValueError("Invalid death penalty decision")
                frame.select(result.target)
                self.log.clear()
                self.log.append(DecisionCompleted(result))
            elif decision.kind is DecisionKind.HAND_LIMIT:
                self.log.clear()
                self.log.append(DecisionCompleted(result))
                discard_excess_loot(self, cast(HandCardTarget, result.target))
            else:
                sequence = self._sequences[-1]
                sequence.execution.receive_decision(sequence.current.stack_id, result)
                self.log.clear()
                self.log.append(DecisionCompleted(result))
                self._drive_sequence(sequence)
        finally:
            self._applying_command = False

    def _complete_command(self) -> StepResult:
        if self.inline_replacement is None and self.item_payment is None:
            self._check_bonus_soul_command_victory()
            self._advance_after_command()
        self.assert_card_conservation()
        return StepResult(events=tuple(self.log.events))

    def _check_bonus_soul_command_victory(self) -> None:
        """Handle grants outside the stack, e.g. start loot and purchases."""
        if (
            self.game_over
            or self.setup_completion is not None
            or self._sequences
            or self.death_frames
        ):
            return
        if any(
            isinstance(event, SoulGranted)
            and event.card_ref.card_id in BONUS_SOUL_REGISTRY
            for event in self.log.events
        ):
            self.check_soul_victory()

    def _advance_after_command(self) -> None:
        self._retire_removed_children()
        # A respondable child can have a placement choice from a response above it.
        placement_open = (
            not self._sequences or self._sequences[-1].queued_child is not None
        )
        if self.setup_completion is not None and not self.game_over:
            self.resolve_setup_triggers()
        elif not self.game_over and placement_open:
            self.activate_next_trigger()
        if not self.game_over:
            advance_death_frames(self)
        if not self.game_over and self.inline_replacement is None:
            finish_active_death_cleanup(self)

    def execution_frames(self) -> tuple[ExecutionFrame, ...]:
        """Trusted inspection in resolution order."""
        return tuple(
            frame
            for sequence in self._sequences
            for frame in sequence.execution.frames()
        )

    def waiting_sequence(self) -> tuple[ExecutionFrame, PrintedSequence] | None:
        """Trusted inspection of the innermost sequence that is resolving."""
        if not self._sequences:
            return None
        item = self._sequences[-1].current
        effect = self._printed_effect(item)
        if effect is None:
            return None
        return self._sequences[-1].execution.frame(item.stack_id), effect

    def resolving_items(self) -> tuple[StackItem, ...]:
        return tuple(item for sequence in self._sequences for item in sequence.chain)

    def pending_rolls(self) -> tuple[RollView, ...]:
        return tuple(die.roll.view() for die in pending_dice(self))

    @staticmethod
    def _printed_effect(item: StackItem) -> PrintedSequence | None:
        effect = item.effect
        if isinstance(effect, (PlayLootEffect, EventCardEffect)):
            effect = effect.inner
        return effect if isinstance(effect, PrintedSequence) else None

    def _resolve_stack_item(self, item: StackItem) -> None:
        if self._sequences:
            sequence = self._sequences[-1]
            wait = sequence.execution.frame(sequence.current.stack_id).waiting
            if isinstance(wait, WaitForChild) and wait.stack_id == item.stack_id:
                self._admit_child(sequence, item)
                self._drive_sequence(sequence)
                return
        item = prepare_resource_resolution(prepare_damage_resolution(item, self), self)
        effect = self._printed_effect(item)
        if effect is not None:
            sequence = ResolvingSequence(
                effect.start(replace(item, effect=effect), self), [item]
            )
            self._sequences.append(sequence)
            self._drive_sequence(sequence)
            return
        valid = item.effect.validate(self.state)
        if valid:
            item.effect.apply(self.state)
        self._finish_stack_item(item, fizzled=not valid, committed=valid)

    def _admit_child(self, sequence: ResolvingSequence, item: StackItem) -> None:
        assert isinstance(item.effect, PrintedSequence)
        sequence.execution.start_child(
            sequence.current.stack_id,
            item,
            item.effect.instruction_keys,
            self.priority.snapshot(),
        )
        sequence.chain.append(item)
        sequence.queued_child = None

    def _retire_removed_children(self) -> None:
        # Legacy combat cleanup can drain a scripted child while a response resolves.
        for _ in range(len(self._sequences)):
            if not self._sequences:
                return
            sequence = self._sequences[-1]
            child = sequence.queued_child
            if child is None or self.stack.contains(child.stack_id):
                return
            self._applying_command = True
            try:
                self._admit_child(sequence, child)
                if isinstance(child.effect, DiceSequence):
                    child.effect.cancel(self, "child_removed")
                sequence.execution.advance(
                    child.stack_id, lambda *_: Stop(StopReason.CANCELLED)
                )
                self._drive_sequence(sequence)
            finally:
                self._applying_command = False

    def _drive_sequence(self, sequence: ResolvingSequence) -> None:
        # A defective automatic child producer cannot keep a single command running forever.
        for _ in range(MAX_AUTOMATIC_SEQUENCE_TRANSITIONS):
            item = sequence.current
            effect = self._printed_effect(item)
            assert effect is not None
            frame = sequence.execution.frame(item.stack_id)
            if frame.status is ExecutionStatus.READY:
                frame = effect.advance(sequence.execution, item.stack_id, self)
            if isinstance(frame.waiting, WaitForDecision):
                decision = frame.waiting.decision
                if decision.candidates:
                    return
                result = DecisionResult(
                    decision.decision_id,
                    decision.owner_id,
                    DecisionOutcome.NO_ELIGIBLE_TARGET,
                )
                sequence.execution.receive_decision(item.stack_id, result)
                self.log.append(DecisionCompleted(result))
                continue
            if isinstance(frame.waiting, WaitForChild):
                child = self.stack.top()
                if child is None or child.stack_id != frame.waiting.stack_id:
                    raise ValueError("waiting child must be placed on top of the stack")
                if child.metadata.kind not in (
                    StackKind.SYSTEM,
                    StackKind.DIE_ROLL,
                ) or not isinstance(child.effect, PrintedSequence):
                    raise ValueError("invalid scripted child entry")
                if frame.waiting.opens_priority:
                    sequence.queued_child = child
                    self.priority.reset_to(child.controller_id)
                    return
                self._admit_child(sequence, self.stack.pop())
                continue
            if frame.outcome is None:
                raise RuntimeError(
                    "sequence returned without a wait or a terminal outcome"
                )
            if frame.parent_stack_id is None:
                self._sequences.pop()
                if isinstance(item.effect, EventCardEffect) or (
                    isinstance(item.effect, PlayLootEffect)
                    and frame.status is ExecutionStatus.COMPLETED
                ):
                    item.effect.complete()
                self._finish_stack_item(
                    item,
                    fizzled=frame.status is not ExecutionStatus.COMPLETED,
                    committed=any(
                        child.completed for child in sequence.execution.frames()
                    ),
                    reason=(
                        frame.outcome.reason.value
                        if isinstance(frame.outcome, Stop)
                        and frame.outcome.reason is not StopReason.INVALID
                        else "validate_failed"
                    ),
                )
                return
            if frame.status is ExecutionStatus.COMPLETED:
                self.log.append(
                    StackItemResolved(stack_id=item.stack_id, label=item.label)
                )
            elif not any(
                isinstance(event, EffectFizzled) and event.stack_id == item.stack_id
                for event in self.log.events
            ):
                self.log.append(
                    EffectFizzled(
                        stack_id=item.stack_id, reason="child_failed", label=item.label
                    )
                )
            sequence.chain.pop()
            parent = sequence.execution.receive_child(
                frame.parent_stack_id, frame.stack_id
            )
            self.priority.restore(parent.priority)
        raise RuntimeError("too many automatic continuation transitions in one command")

    def _finish_stack_item(
        self,
        item: StackItem,
        *,
        fizzled: bool,
        committed: bool,
        reason: str = "validate_failed",
    ) -> None:
        if fizzled:
            if isinstance(item.effect, PlayLootEffect):
                item.effect.discard()
            self.log.append(
                EffectFizzled(stack_id=item.stack_id, reason=reason, label=item.label)
            )
        else:
            self.log.append(StackItemResolved(stack_id=item.stack_id, label=item.label))
        if committed:
            damage = item.effect
            if isinstance(damage, DamageReplacementSequence):
                damage = damage.damage
            miss = damage if isinstance(damage, CombatMissDamageEffect) else None
            if miss is not None and miss.damage_dealt > 0:
                from foursouls.engine.events import DamageDealt

                self.emit(
                    DamageDealt(
                        source_player_id=None,
                        source_monster_slot=miss.combat.defender_slot,
                        target_player_id=miss.attacker_id,
                        target_monster_slot=None,
                        amount=miss.damage_dealt,
                        reason="combat_miss",
                        damage_type="combat",
                        source_card_ref=miss.combat.monster_ref,
                    )
                )
            # Stack player deaths first so simultaneous monster deaths resolve first.
            queue_player_deaths(self)
            roll = damage.roll if isinstance(damage, CombatHitDamageEffect) else 0
            queue_pending_monster_deaths(
                self, roll, lambda: self._finish_resolution_boundary(item)
            )
        else:
            self._finish_resolution_boundary(item)

    def _finish_resolution_boundary(self, item: StackItem) -> None:
        # Event cleanup records only vacancies it actually created.
        # Refill after this resolution/death cleanup, before phase flow.
        service_pending_monster_refills(self)
        service_pending_shop_refills(self)
        # Reopen at the rules boundary, including after cancellation or fizzle.
        self.priority.reset_to(self.roll_priority or self.state.active_player_id)
        self.roll_priority = None
        next_item = self.stack.top()
        # Automatic setup damage still has to resolve when its ability only queued it.
        if not (
            self.setup_completion is not None
            and item.metadata.is_ability
            and next_item is not None
            and next_item.stack_id > item.stack_id
            and next_item.metadata.kind is StackKind.ABILITY_DAMAGE
            and next_item.metadata.source_ref == item.metadata.source_ref
        ):
            self.check_soul_victory()
        if not self.game_over:
            self.activate_next_trigger()

    def soul_total(self, player_id: PlayerId) -> int:
        souls = self.state.get_player(player_id).souls
        return sum(soul_value(soul.card_id) for soul in souls)

    def check_soul_victory(self) -> None:
        """Adjudicate all eligible seats after the current resolution."""
        if self.game_over:
            return

        for player_id in self.state.turn_order:
            total = self.soul_total(player_id)
            if total >= SOULS_TO_WIN:
                if self.setup_completion is not None:
                    self._record_setup_completion(self.setup_completion)
                self.log.append(GameWon(player_id=player_id, soul_count=total))
                self.game_over = True

    def _apply_command(self, command: Command) -> None:
        if isinstance(command, PassPriority):
            passing_player = self.priority.current()
            self.log.append(PriorityPassed(player_id=passing_player))
            self.priority.pass_priority()

            if self.priority.all_passed():
                if not self.stack.empty():
                    self._resolve_stack_item(self.stack.pop())
                elif not self._sequences:
                    self.log.append(AllPlayersPassed())
                    self.priority.reset_to(self.state.active_player_id)
                    on_all_passed_empty_stack(self)

        elif isinstance(command, EndTurn):
            declare_end_turn(self)

        elif isinstance(command, PlayLoot):
            on_play_loot(self, command.card_ref, target=command.target)

        elif isinstance(command, ActivateCharacterAbility):
            on_activate_character_ability(self)

        elif isinstance(command, (DeclarePurchase, BuyShop, BuyTreasureDeck)):
            on_purchase(self, command)

        elif isinstance(command, ActivateItem):
            on_activate_item(self, command)

        elif isinstance(command, AttackMonsterDeck):
            reveal_deck_attack(self)
            self.attack_target_pending = False

        elif isinstance(command, PlaceRevealedMonster):
            place_revealed_monster(self, command.slot_index)

        elif isinstance(command, AttackMonster):
            self.attack_target_pending = False
            enter_combat(self, command.slot_index)

        elif isinstance(command, DeclareAttack):
            self.attack_declared = True
            self.attack_target_pending = False
            active_id = self.state.active_player_id
            self.priority.reset_to(active_id)
            self.emit(AttackDeclared(active_id))

        else:
            raise NotImplementedError(f"Unsupported command: {command}")
