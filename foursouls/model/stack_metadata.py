from dataclasses import dataclass
from enum import StrEnum

from foursouls.model.refs import CardRef


class StackKind(StrEnum):
    LOOT_PLAY = "loot_play"
    ACTIVATED_ABILITY = "activated_ability"
    TRIGGERED_ABILITY = "triggered_ability"
    MONSTER_EVENT = "monster_event"
    DIE_ROLL = "die_roll"
    COMBAT_DAMAGE = "combat_damage"
    ABILITY_DAMAGE = "ability_damage"
    DEATH = "death"
    SYSTEM = "system"
    SYNTHETIC_TEST = "synthetic_test"


class StackSourceKind(StrEnum):
    LOOT = "loot"
    ITEM = "item"
    CHARACTER = "character"
    MONSTER = "monster"
    RULES = "rules"

    @classmethod
    def for_zone(cls, zone: str) -> "StackSourceKind":
        """Return the source kind for an ability source zone.

        Curses are monster-deck cards, both in a slot and under a controller.
        """
        if zone in ("monster_slot", "curse"):
            return cls.MONSTER
        return cls(zone)


class ActivationMode(StrEnum):
    TAP = "tap"
    PAID = "paid"


class CancellationScope(StrEnum):
    ANY_ABILITY_OR_LOOT = "any_ability_or_loot"
    ITEM_ACTIVATION = "item_activation"
    ITEM_ACTIVATION_OR_LOOT = "item_activation_or_loot"
    DEATH = "death"

    def matches(self, metadata: "StackMetadata") -> bool:
        if self is CancellationScope.DEATH:
            return metadata.kind is StackKind.DEATH
        if self is CancellationScope.ANY_ABILITY_OR_LOOT:
            return metadata.is_cancellation_unit
        if metadata.kind is StackKind.LOOT_PLAY:
            return self is CancellationScope.ITEM_ACTIVATION_OR_LOOT
        return (
            metadata.kind is StackKind.ACTIVATED_ABILITY
            and metadata.source_kind is StackSourceKind.ITEM
            and metadata.activation_mode in (ActivationMode.TAP, ActivationMode.PAID)
        )


@dataclass(frozen=True, slots=True)
class StackMetadata:
    """Source snapshot captured at enqueue time. A source ref is provenance."""

    kind: StackKind
    source_kind: StackSourceKind
    source_ref: CardRef | None = None
    zone_entry_id: str | None = None
    ability_id: str | None = None
    ability_instance_id: str | None = None
    activation_mode: ActivationMode | None = None
    virtual_loot: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.kind, StackKind) or not isinstance(
            self.source_kind, StackSourceKind
        ):
            raise TypeError("stack kind and source kind must be enum members")
        self._validate_identifiers()
        if self.source_kind is StackSourceKind.RULES:
            if self.source_ref is not None:
                raise ValueError("rules sources cannot carry a card reference")
        elif not isinstance(self.source_ref, CardRef):
            raise ValueError("card sources require a physical CardRef")
        if self.zone_entry_id is not None and self.source_ref is None:
            raise ValueError("zone identity requires a card source")
        if (
            self.kind is StackKind.LOOT_PLAY
            and self.source_kind is not StackSourceKind.LOOT
        ):
            raise ValueError("a loot play requires a loot card source")
        if (
            self.kind is StackKind.MONSTER_EVENT
            and self.source_kind is not StackSourceKind.MONSTER
        ):
            raise ValueError("a monster event requires a monster card source")
        if (
            self.kind in (StackKind.SYSTEM, StackKind.SYNTHETIC_TEST)
            and self.source_ref is not None
        ):
            raise ValueError("system and test entries require a rules source")
        if self.virtual_loot and self.kind is not StackKind.LOOT_PLAY:
            raise ValueError("virtual loot requires a loot play")
        if self.is_ability != (self.ability_id is not None):
            raise ValueError(
                "ability IDs are required and reserved for ability entries"
            )
        if self.is_ability and self.source_ref is None:
            raise ValueError("ability entries require a card source")
        if self.ability_instance_id is not None and not self.is_ability:
            raise ValueError("ability instance IDs require an ability entry")
        if self.activation_mode is not None and (
            self.kind is not StackKind.ACTIVATED_ABILITY
            or not isinstance(self.activation_mode, ActivationMode)
        ):
            raise ValueError("activation mode requires an activated ability")

    def _validate_identifiers(self) -> None:
        for identifier in (
            self.zone_entry_id,
            self.ability_id,
            self.ability_instance_id,
        ):
            if identifier is not None and (
                not isinstance(identifier, str) or not identifier
            ):
                raise ValueError("stack metadata identifiers must be nonempty strings")

    @property
    def is_ability(self) -> bool:
        return self.kind in (
            StackKind.ACTIVATED_ABILITY,
            StackKind.TRIGGERED_ABILITY,
            StackKind.MONSTER_EVENT,
        )

    @property
    def holds_physical_card(self) -> bool:
        """Only played loot occupies the stack as an authoritative card location."""
        return self.physical_card_ref is not None

    @property
    def physical_card_ref(self) -> CardRef | None:
        if self.kind is StackKind.LOOT_PLAY and not self.virtual_loot:
            return self.source_ref
        return None

    @property
    def is_cancellation_unit(self) -> bool:
        """Structural eligibility. Individual cancellation cards may narrow this."""
        return self.kind is StackKind.LOOT_PLAY or self.is_ability
