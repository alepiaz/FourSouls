from __future__ import annotations

from dataclasses import dataclass, field
from typing import TypeVar

from foursouls.engine.events import (
    AttackDeclared,
    CardsWouldBeDrawn,
    CardWouldBeDestroyed,
    CoinsWouldBeGained,
    CoinsWouldBeLost,
    CombatRollResult,
    DamageDealt,
    DamageWouldBeDealt,
    DeathPenaltyPaid,
    DebugEvent,
    Event,
    EventEntered,
    ItemActivated,
    ItemGiven,
    MonsterDeathWouldOccur,
    MonsterDied,
    MonsterEnteredActiveSlot,
    MonsterRewardsGained,
    PlayerDied,
    PreventionWouldBeGranted,
    RollFinalized,
    TreasureWouldBeAcquired,
    TurnEnding,
    TurnStarted,
)
from foursouls.model.abilities import (
    AbilityContext,
    AbilityDefinition,
    AbilityInstance,
    AbilityKind,
    AbilitySource,
    AllMonstersSelector,
    ChoiceSelector,
)
from foursouls.model.decisions import BindingStage
from foursouls.model.refs import PlayerId

EventT = TypeVar("EventT", bound=Event)


_ABILITY_EVENT_TYPES = {
    event_type.__name__: event_type
    for event_type in (
        AttackDeclared,
        CombatRollResult,
        DamageDealt,
        CardsWouldBeDrawn,
        CardWouldBeDestroyed,
        CoinsWouldBeGained,
        CoinsWouldBeLost,
        TreasureWouldBeAcquired,
        PreventionWouldBeGranted,
        DamageWouldBeDealt,
        ItemActivated,
        ItemGiven,
        EventEntered,
        MonsterDeathWouldOccur,
        MonsterDied,
        MonsterEnteredActiveSlot,
        MonsterRewardsGained,
        DeathPenaltyPaid,
        PlayerDied,
        RollFinalized,
        TurnEnding,
        TurnStarted,
    )
}


@dataclass(frozen=True, slots=True)
class EventSubscription:
    subscription_id: int
    event_type: type[Event]
    ability: AbilityInstance

    @property
    def zone_entry_id(self) -> str:
        return self.ability.source.zone_entry_id


@dataclass(slots=True)
class EventDispatcher:
    _subscriptions: dict[type[Event], list[EventSubscription]] = field(
        default_factory=dict
    )
    _next_subscription_id: int = 1

    def register_source(
        self,
        source: AbilitySource,
        definitions: tuple[AbilityDefinition, ...],
        controller: PlayerId,
    ) -> None:
        for index, definition in enumerate(definitions):
            if definition.trigger is None:
                continue
            event_name = definition.trigger.event_type
            event_type = _ABILITY_EVENT_TYPES.get(event_name)
            if event_type is None:
                raise ValueError(f"unsupported ability event: {event_name}")
            self.subscribe(
                event_type,
                AbilityInstance(
                    f"{source.zone_entry_id}:{index}:{definition.ability_id}",
                    definition,
                    source,
                    controller,
                ),
            )

    def subscribe(
        self,
        event_type: type[EventT],
        ability: AbilityInstance,
    ) -> EventSubscription:
        if not issubclass(event_type, Event):
            raise TypeError("event_type must be an Event subclass")

        if issubclass(event_type, DebugEvent):
            raise ValueError("debug payloads cannot enter execution context")
        trigger = ability.definition.trigger
        if trigger is None:
            raise ValueError("only abilities with event triggers can subscribe")
        if trigger.event_type != event_type.__name__:
            raise ValueError(
                f"ability expects {trigger.event_type}, not {event_type.__name__}"
            )

        resolving = False
        for selector in ability.definition.targets:
            if getattr(selector, "stage", None) is BindingStage.RESOLUTION:
                if (
                    ability.definition.kind is not AbilityKind.TRIGGERED
                    or not isinstance(selector, (ChoiceSelector, AllMonstersSelector))
                ):
                    raise ValueError(
                        "resolution binding requires a triggered choice or group"
                    )
                resolving = True
            elif resolving:
                raise ValueError("placement bindings must precede resolution bindings")

        subscriptions = self._subscriptions.setdefault(event_type, [])
        if any(
            item.ability.instance_id == ability.instance_id for item in subscriptions
        ):
            raise ValueError(
                f"ability instance {ability.instance_id!r} is already subscribed "
                f"to {event_type.__name__}"
            )

        subscription = EventSubscription(
            subscription_id=self._next_subscription_id,
            event_type=event_type,
            ability=ability,
        )
        self._next_subscription_id += 1
        subscriptions.append(subscription)
        return subscription

    def unsubscribe(self, subscription_id: int) -> bool:
        for event_type, subscriptions in tuple(self._subscriptions.items()):
            remaining = [
                item
                for item in subscriptions
                if item.subscription_id != subscription_id
            ]
            if len(remaining) == len(subscriptions):
                continue
            if remaining:
                self._subscriptions[event_type] = remaining
            else:
                del self._subscriptions[event_type]
            return True
        return False

    def unsubscribe_zone_entry(self, zone_entry_id: str) -> int:
        removed = 0
        for event_type, subscriptions in tuple(self._subscriptions.items()):
            remaining = [
                item for item in subscriptions if item.zone_entry_id != zone_entry_id
            ]
            removed += len(subscriptions) - len(remaining)
            if remaining:
                self._subscriptions[event_type] = remaining
            else:
                del self._subscriptions[event_type]
        return removed

    def source_abilities(self, zone_entry_id: str) -> dict[str, AbilityInstance]:
        return {
            entry.ability.definition.ability_id: entry.ability
            for subscriptions in self._subscriptions.values()
            for entry in subscriptions
            if entry.zone_entry_id == zone_entry_id
        }

    def ability_instance(self, instance_id: str) -> AbilityInstance | None:
        """Return the subscribed ability with this runtime identity, if any."""
        return next(
            (
                entry.ability
                for subscriptions in self._subscriptions.values()
                for entry in subscriptions
                if entry.ability.instance_id == instance_id
            ),
            None,
        )

    def dispatch(
        self,
        event: Event,
        *,
        active_player_id: PlayerId | None = None,
        priority_holder_id: PlayerId | None = None,
    ) -> tuple[AbilityContext, ...]:
        subscriptions = tuple(self._subscriptions.get(type(event), ()))
        triggering_player = None
        if isinstance(
            event,
            (TurnStarted, TurnEnding, AttackDeclared, PlayerDied, DeathPenaltyPaid),
        ):
            triggering_player = event.player_id
        elif isinstance(event, ItemGiven):
            triggering_player = event.giver_id
        elif isinstance(event, MonsterRewardsGained):
            triggering_player = event.attacker_id
        return tuple(
            AbilityContext.capture(
                item.ability,
                event=event,
                active_player_id=active_player_id,
                priority_holder_id=priority_holder_id,
                triggering_player=triggering_player,
            )
            for item in subscriptions
        )

    def subscriptions_for(
        self,
        event_type: type[EventT],
    ) -> tuple[EventSubscription, ...]:
        return tuple(self._subscriptions.get(event_type, ()))
