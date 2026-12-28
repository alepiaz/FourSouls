from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from foursouls.engine.events import (
    CardWouldBeDestroyed,
    CombatRollResult,
    DamageDealt,
    DamageWouldBeDealt,
    EventEntered,
    MonsterDeathWouldOccur,
    MonsterDied,
    MonsterEnteredActiveSlot,
    MonsterRewardsGained,
    RollFinalized,
)
from foursouls.model.abilities import (
    AbilityContext,
    AbilityInstance,
    AlwaysCondition,
    CombatDamageCondition,
    ConditionDefinition,
    EventSourceIsAbilitySourceCondition,
    EventSourceIsNotAbilitySourceCondition,
    EventTargetIsAbilitySourceCondition,
    PositiveDamageCondition,
    RollEqualsCondition,
    RollInCondition,
    SourceInZoneCondition,
    TriggeringPlayerIsControllerCondition,
)
from foursouls.model.refs import CardRef

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game


@dataclass(frozen=True, slots=True)
class ConditionEvaluationState:
    active_zone_entry_ids: frozenset[str] = frozenset()
    # The zone entry of each monster slot's occupant, by slot index.
    monster_slot_entries: tuple[str | None, ...] = ()

    @classmethod
    def of(cls, game: Game) -> ConditionEvaluationState:
        entries: tuple[str | None, ...] = ()
        if game.zones is not None:
            slots = game.zones.monster_slots
            entries = tuple(
                None if monster is None else monster.zone_entry_id
                for monster in map(slots.get, range(len(slots)))
            )
        return cls(
            active_zone_entry_ids=game.zone_identities.active_zone_entry_ids,
            monster_slot_entries=entries,
        )


_EMPTY_EVALUATION_STATE = ConditionEvaluationState()


class ConditionEvaluator:
    def matches(
        self,
        ability: AbilityInstance,
        context: AbilityContext,
        state: ConditionEvaluationState = _EMPTY_EVALUATION_STATE,
    ) -> bool:
        if context.ability_instance_id != ability.instance_id:
            raise ValueError("ability context belongs to a different instance")

        event = context.triggering_event
        trigger = ability.definition.trigger
        if event is None or trigger is None:
            return False
        if trigger.event_type != type(event).__name__:
            return False

        return all(
            self.evaluate(condition, context, state)
            for condition in ability.definition.conditions
        )

    def evaluate(
        self,
        condition: ConditionDefinition,
        context: AbilityContext,
        state: ConditionEvaluationState,
    ) -> bool:
        event = context.triggering_event

        if isinstance(condition, AlwaysCondition):
            return True

        if isinstance(condition, (RollEqualsCondition, RollInCondition)):
            return self._matches_roll(condition, context)

        if isinstance(condition, TriggeringPlayerIsControllerCondition):
            return context.triggering_player_id == context.controller_id

        if isinstance(condition, PositiveDamageCondition):
            return (
                isinstance(event, (DamageDealt, DamageWouldBeDealt))
                and event.amount > 0
            )

        if isinstance(condition, CombatDamageCondition):
            return (
                isinstance(event, (DamageDealt, DamageWouldBeDealt))
                and event.damage_type == "combat"
            )

        if isinstance(condition, SourceInZoneCondition):
            return (
                context.source.zone == condition.zone
                and context.source.zone_entry_id in state.active_zone_entry_ids
            )

        if isinstance(
            condition,
            (
                EventSourceIsAbilitySourceCondition,
                EventSourceIsNotAbilitySourceCondition,
            ),
        ):
            # Fail closed: an event without a defined source never matches,
            # including the negated form.
            source_ref = self._event_source_ref(event)
            if source_ref is None:
                return False
            is_source = source_ref == context.source.card_ref
            if isinstance(condition, EventSourceIsAbilitySourceCondition):
                return is_source
            return not is_source

        if isinstance(condition, EventTargetIsAbilitySourceCondition):
            if isinstance(event, CombatRollResult):
                return self._attacks_source(event, context, state)
            return (
                isinstance(
                    event,
                    (CardWouldBeDestroyed, DamageWouldBeDealt, MonsterDeathWouldOccur),
                )
                and (
                    event.card_ref
                    if isinstance(event, (CardWouldBeDestroyed, MonsterDeathWouldOccur))
                    else event.target_card_ref
                )
                == context.source.card_ref
            )

        raise TypeError(f"Unsupported condition: {type(condition).__name__}")

    @staticmethod
    def _attacks_source(
        event: CombatRollResult,
        context: AbilityContext,
        state: ConditionEvaluationState,
    ) -> bool:
        """Whether the attack roll was made against this ability's incarnation."""
        entries = state.monster_slot_entries
        return (
            context.source.zone == "monster_slot"
            and 0 <= event.defender_slot < len(entries)
            and entries[event.defender_slot] == context.source.zone_entry_id
        )

    @staticmethod
    def _event_source_ref(event: object) -> CardRef | None:
        if isinstance(
            event,
            (
                MonsterDied,
                MonsterRewardsGained,
                MonsterDeathWouldOccur,
                MonsterEnteredActiveSlot,
                EventEntered,
            ),
        ):
            return event.card_ref
        if isinstance(event, (DamageDealt, DamageWouldBeDealt)):
            return event.source_card_ref
        return None

    @staticmethod
    def _matches_roll(
        condition: RollEqualsCondition | RollInCondition, context: AbilityContext
    ) -> bool:
        event = context.triggering_event
        if isinstance(event, RollFinalized):
            roll = event.value
        elif isinstance(event, MonsterDied):
            roll = event.kill_roll
        elif isinstance(event, (CombatRollResult, DamageWouldBeDealt)):
            roll = event.roll
        else:
            return False
        return (
            roll == condition.value
            if isinstance(condition, RollEqualsCondition)
            else roll in condition.values
        )
