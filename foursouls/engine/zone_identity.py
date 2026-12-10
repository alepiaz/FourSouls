from __future__ import annotations

from dataclasses import dataclass, field, replace

from foursouls.model.abilities import AbilitySource
from foursouls.model.refs import CardRef, InstanceId
from foursouls.model.target import (
    AnyTarget,
    CharacterTarget,
    CurseTarget,
    ItemTarget,
    MonsterTarget,
    SoulTarget,
)


@dataclass(slots=True)
class ZoneIdentityRegistry:
    _generation_by_instance: dict[InstanceId, int] = field(default_factory=dict)
    _known_cards: dict[InstanceId, CardRef] = field(default_factory=dict)
    _active_targets: dict[str, AnyTarget] = field(default_factory=dict)
    _active_sources: dict[str, AbilitySource] = field(default_factory=dict)
    _active_by_instance: dict[InstanceId, str] = field(default_factory=dict)
    _item_predecessors: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def enter(
        self,
        card_ref: CardRef,
        *,
        zone: str,
        target: AnyTarget,
    ) -> AbilitySource:
        if card_ref.instance_id in self._active_by_instance:
            raise ValueError(
                f"card instance {card_ref.instance_id!r} is already in an active zone"
            )
        known = self._known_cards.get(card_ref.instance_id)
        if known is not None and known != card_ref:
            raise ValueError(
                f"changed definition for card instance {card_ref.instance_id!r}"
            )

        generation = self._generation_by_instance.get(card_ref.instance_id, 0) + 1
        self._known_cards[card_ref.instance_id] = card_ref
        self._generation_by_instance[card_ref.instance_id] = generation
        zone_entry_id = f"{card_ref.instance_id}:{zone}:{generation}"
        source = AbilitySource(
            card_ref=card_ref,
            zone=zone,
            zone_entry_id=zone_entry_id,
        )
        if isinstance(
            target,
            (MonsterTarget, CharacterTarget, ItemTarget, SoulTarget, CurseTarget),
        ):
            target = replace(target, card_ref=card_ref, zone_entry_id=zone_entry_id)
        self._active_targets[zone_entry_id] = target
        self._active_sources[zone_entry_id] = source
        self._active_by_instance[card_ref.instance_id] = zone_entry_id
        return source

    def active_source(
        self,
        card_ref: CardRef,
        *,
        zone: str,
    ) -> AbilitySource | None:
        zone_entry_id = self._active_by_instance.get(card_ref.instance_id)
        source = (
            self._active_sources.get(zone_entry_id)
            if zone_entry_id is not None
            else None
        )
        if source is not None and source.card_ref == card_ref and source.zone == zone:
            return source
        return None

    def leave(self, zone_entry_id: str) -> bool:
        source = self._active_sources.pop(zone_entry_id, None)
        if source is None:
            return False
        self._item_predecessors.pop(zone_entry_id, None)
        del self._active_targets[zone_entry_id]
        del self._active_by_instance[source.card_ref.instance_id]
        return True

    def item_control_history(self, zone_entry_id: str) -> tuple[str, ...]:
        return (*self._item_predecessors.get(zone_entry_id, ()), zone_entry_id)

    def bind_item_control_history(
        self, zone_entry_id: str, previous_entries: tuple[str, ...]
    ) -> None:
        self._item_predecessors[zone_entry_id] = previous_entries

    def resolve_continuous_item(self, target: ItemTarget) -> ItemTarget | None:
        # Owner registration can change while the object stays in the play zone.
        source = self.active_source(target.card_ref, zone="item")
        if source is None or target.zone_entry_id not in self.item_control_history(
            source.zone_entry_id
        ):
            return None
        current = self.resolve(source.zone_entry_id)
        return current if isinstance(current, ItemTarget) else None

    def matches(
        self, card_ref: CardRef, *, zone: str, target: AnyTarget, zone_entry_id: str
    ) -> bool:
        source = self.active_source(card_ref, zone=zone)
        return (
            source is not None
            and source.zone_entry_id == zone_entry_id
            and self.resolve(zone_entry_id) == target
        )

    def active_bindings(self) -> tuple[tuple[AbilitySource, AnyTarget], ...]:
        return tuple(
            (source, self._active_targets[entry_id])
            for entry_id, source in self._active_sources.items()
        )

    def resolve(self, zone_entry_id: str) -> AnyTarget | None:
        return self._active_targets.get(zone_entry_id)

    def is_active(self, zone_entry_id: str) -> bool:
        return zone_entry_id in self._active_targets

    @property
    def active_zone_entry_ids(self) -> frozenset[str]:
        return frozenset(self._active_targets)
