from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Optional

from foursouls.engine.ability_engine import AbilityEngine
from foursouls.engine.duration import DurationManager
from foursouls.engine.conservation import PhysicalCardManifest
from foursouls.engine.event_dispatcher import EventDispatcher
from foursouls.engine.events import (
    AllPlayersPassed,
    EffectFizzled,
    Event,
    StackItemPushed,
    StackItemResolved,
    PriorityPassed,
)
from foursouls.engine.game_zones import GameZones
from foursouls.engine.log import EventLog
from foursouls.engine.priority import PriorityManager
from foursouls.engine.printed_sequence import PrintedSequence
from foursouls.engine.continuation import ExecutionStatus, Stop, StopReason
from foursouls.engine.replacement import ReplacementPipeline
from foursouls.engine.rng import RNG
from foursouls.engine.stack import Stack, StackItem
from foursouls.engine.zone_identity import ZoneIdentityRegistry
from foursouls.model.abilities import AbilityContext, AbilitySource
from foursouls.model.decisions import PendingDecision
from foursouls.model.combat_state import CombatState
from foursouls.model.commands import ActivateCharacterAbility, ActivateItem, AttackMonster, AttackMonsterDeck, PlaceRevealedMonster, BuyShop, ChooseTarget, Command, DeclineDecision, EndTurn, PassPriority, PlayLoot, RollCombat
from foursouls.model.effects import Effect
from foursouls.model.game_state import GameState
from foursouls.model.refs import CardRef, PlayerId
from foursouls.model.stack_metadata import StackMetadata
from foursouls.model.target import AnyTarget, CharacterTarget, ItemTarget, MonsterTarget, SoulTarget
from foursouls.rulesets.base_rules import BaseRuleset
from foursouls.rulesets.common.combat import check_all_monster_deaths_out_of_combat, check_combat_attacker_death, check_combat_defender_death, enter_combat, reveal_deck_attack, place_revealed_monster, resolve_roll
from foursouls.rulesets.common.combat import service_pending_monster_refills
from foursouls.rulesets.common.effects import CombatMissDamageEffect, PlayLootEffect
from foursouls.rulesets.common.loot import on_play_loot
from foursouls.rulesets.common.shop import on_buy_shop
from foursouls.rulesets.common.items import on_activate_item
from foursouls.rulesets.common.turn import on_activate_character_ability, on_all_passed_empty_stack, on_end_turn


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
class Game:
    state: GameState
    ruleset: BaseRuleset = field(default_factory=BaseRuleset)

    zones: Optional[GameZones] = None
    combat: Optional[CombatState] = None
    game_over: bool = False
    pending_deck_attack: Optional[CardRef] = None
    pending_monster_refills: set[int] = field(default_factory=set, init=False)
    rng: RNG = field(default_factory=RNG)
    stack: Stack = field(default_factory=Stack)
    priority: PriorityManager = field(init=False)
    _applying_command: bool = field(default=False, init=False)
    _placement_deferred: bool = field(default=False, init=False)
    log: EventLog = field(default_factory=EventLog)
    event_dispatcher: EventDispatcher = field(default_factory=EventDispatcher)
    ability_engine: AbilityEngine = field(default_factory=AbilityEngine)
    replacements: ReplacementPipeline = field(
        default_factory=ReplacementPipeline
    )
    zone_identities: ZoneIdentityRegistry = field(
        default_factory=ZoneIdentityRegistry
    )
    durations: DurationManager = field(default_factory=DurationManager)
    # Opt-in for deliberately incomplete test fixtures, not production profiles.
    allow_synthetic_cards: bool = field(default=False, kw_only=True)
    physical_manifest: Optional[PhysicalCardManifest] = field(default=None, kw_only=True)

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

    def register_play_card(self, zone: str, target: CharacterTarget | ItemTarget | SoulTarget):
        source = self.zone_identities.active_source(target.card_ref, zone=zone)
        if source is None:
            source = self.zone_identities.enter(target.card_ref, zone=zone, target=target)
        bound = replace(target, zone_entry_id=source.zone_entry_id)
        if self.zone_identities.resolve(source.zone_entry_id) != bound:
            raise ValueError("registered card location differs from its current controller")
        return bound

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

    @property
    def pending_decision(self) -> PendingDecision | None:
        pending = self.ability_engine.trigger_queue.peek()
        return pending.choice if pending is not None and not self.game_over else None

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
                target.player_id if isinstance(target, (ItemTarget, CharacterTarget, SoulTarget))
                else None
            )
            captured.append(replace(context, source_target=target, source_controller_id=source_controller))
        return tuple(captured)

    def capture_activation(
        self, source: AbilitySource, *, controller: PlayerId,
        target: ItemTarget | CharacterTarget, selected_target: AnyTarget | None = None,
        beneficiary: PlayerId | None = None,
    ) -> AbilityContext:
        return AbilityContext(
            ability_instance_id=f"{source.zone_entry_id}:tap",
            source=source,
            controller_id=controller,
            ability_id="tap",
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
        self.sync_monster_abilities()
        self.log.append(event)
        return self.ability_engine.observe(event, self)

    def activate_next_trigger(self) -> bool:
        """Place the oldest trigger or open its pre-stack choice at the command boundary."""
        placed = self.ability_engine.resolve_next(self, allow_choice=not self._applying_command)
        self._placement_deferred = (
            self._applying_command and placed is None
            and self.ability_engine.trigger_queue.peek() is not None
        )
        return placed is not None

    def leave_zone_entry(self, zone_entry_id: str) -> bool:
        """Remove all runtime state tied to one card-zone incarnation."""
        if not self.zone_identities.is_active(zone_entry_id):
            return False
        self.event_dispatcher.unsubscribe_zone_entry(zone_entry_id)
        self.durations.expire_zone_entry(zone_entry_id)
        return self.zone_identities.leave(zone_entry_id)

    def push_to_stack(
        self, *, controller_id: PlayerId, metadata: StackMetadata,
        effect: Effect | PrintedSequence, label: str = "",
        context: AbilityContext | None = None,
    ) -> StackItem:
        item = self.stack.push(
            controller_id=controller_id, metadata=metadata, effect=effect, label=label, context=context,
        )
        self.log.append(StackItemPushed(stack_id=item.stack_id, controller_id=item.controller_id, label=item.label))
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
        # The host supplies the seat from its session. Legacy ordinary commands
        # are accepted from trusted in-process callers that already own priority.
        is_response = isinstance(command, (ChooseTarget, DeclineDecision))
        if (is_response and actor is None) or (actor is not None and actor != self.acting_seat):
            raise ValueError("command requires the authorized acting seat")
        if is_response:
            if self.pending_decision is None:
                raise ValueError(f"Illegal decision response: {command}")
            assert actor is not None
            self.ability_engine.answer(command, actor, self)
            # Finish placement at the existing priority holder.
            if self.activate_next_trigger():
                self.priority.reset_to(self.priority.current())
            elif self.stack.empty() and self.pending_decision is None:
                on_all_passed_empty_stack(self)
            self.assert_card_conservation()
            return StepResult(events=tuple(self.log.events))

        legal = self.legal_commands()
        if isinstance(command, (ActivateItem, PlayLoot)) and isinstance(command.target, MonsterTarget):
            if command.target.zone_entry_id is None:
                # Slot-only callers request the current occupant at submission.
                # A previously offered, bound command never rebinds.
                for option in legal:
                    if (type(option) is type(command)
                            and isinstance(option.target, MonsterTarget)
                            and option.target.slot_index == command.target.slot_index
                            and replace(option, target=command.target) == command):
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

        # Open choices only after the producing command finishes its board updates.
        if not self.game_over and (self._placement_deferred or self.stack.empty()):
            deferred = self._placement_deferred
            self.activate_next_trigger()
            if deferred and self.stack.empty() and self.pending_decision is None:
                on_all_passed_empty_stack(self)
        self.assert_card_conservation()
        return StepResult(events=tuple(self.log.events))

    def _apply_command(self, command: Command) -> None:
        if isinstance(command, PassPriority):
            passing_player = self.priority.current()
            self.log.append(PriorityPassed(player_id=passing_player))
            self.priority.pass_priority()

            if self.priority.all_passed():
                if not self.stack.empty():
                    item = self.stack.pop()
                    fizzled = False
                    committed = False
                    if isinstance(item.effect, PrintedSequence):
                        execution = item.effect.start(item, self)
                        frame = item.effect.advance(execution, item.stack_id, self)
                        committed = bool(frame.completed)
                        if frame.status is not ExecutionStatus.COMPLETED:
                            if frame.outcome != Stop(StopReason.INVALID):
                                raise RuntimeError("unexpected outcome from a synchronous printed sequence")
                            fizzled = True
                    elif item.effect.validate(self.state):
                        item.effect.apply(self.state)
                        committed = True
                    else:
                        fizzled = True
                    if fizzled:
                        if isinstance(item.effect, PlayLootEffect):
                            item.effect.discard()
                        self.log.append(EffectFizzled(stack_id=item.stack_id, reason="validate_failed", label=item.label))
                    else:
                        self.log.append(StackItemResolved(stack_id=item.stack_id, label=item.label))
                    if committed:
                        # Any resolved effect may have killed the combat defender
                        # (e.g. Bomb!, item AoE).  Delegate to the shared helper
                        # so the logic lives in exactly one place.
                        check_combat_defender_death(self)
                        # Also handle monsters killed outside of active combat
                        # (e.g. Bomb! vs a non-combat slot, AoE effects).
                        check_all_monster_deaths_out_of_combat(self)
                        # Emit actual miss damage before death cleanup clears combat.
                        miss = (
                            item.effect
                            if isinstance(item.effect, CombatMissDamageEffect)
                            else None
                        )
                        source = None
                        if (
                            miss is not None
                            and miss.damage_dealt > 0
                            and self.zones is not None
                        ):
                            source = self.zones.monster_slots.get(
                                miss.combat.defender_slot
                            )
                            if (
                                source is not None
                                and source.card_ref != miss.combat.monster_ref
                            ):
                                source = None
                        if source is not None:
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
                                    source_card_ref=source.card_ref,
                                )
                            )
                        # Player death may defensively drain the stack. Keep
                        # damage triggers pending until that cleanup completes.
                        check_combat_attacker_death(self)
                    # Event cleanup records only vacancies it actually created.
                    # Refill after this resolution/death cleanup, before phase flow.
                    service_pending_monster_refills(self)
                    # Continue deterministic queued triggers before phase flow.
                    self.activate_next_trigger()
                    # Auto-advance phase after resolution so START does not
                    # require a second empty-stack pass.
                    if self.stack.empty() and not self._placement_deferred:
                        on_all_passed_empty_stack(self)
                    self.priority.reset_to(self.state.active_player_id)
                else:
                    self.log.append(AllPlayersPassed())
                    on_all_passed_empty_stack(self)
                    self.priority.reset_to(self.state.active_player_id)

        elif isinstance(command, EndTurn):
            on_end_turn(self)

        elif isinstance(command, PlayLoot):
            on_play_loot(self, command.card_ref, target=command.target)

        elif isinstance(command, ActivateCharacterAbility):
            on_activate_character_ability(self)

        elif isinstance(command, BuyShop):
            on_buy_shop(self, command.slot_index)

        elif isinstance(command, ActivateItem):
            on_activate_item(self, command.instance_id, command.target)

        elif isinstance(command, AttackMonsterDeck):
            reveal_deck_attack(self)

        elif isinstance(command, PlaceRevealedMonster):
            place_revealed_monster(self, command.slot_index)

        elif isinstance(command, AttackMonster):
            enter_combat(self, command.slot_index)

        elif isinstance(command, RollCombat):
            resolve_roll(self)

        else:
            raise NotImplementedError(f"Unsupported command: {command}")
