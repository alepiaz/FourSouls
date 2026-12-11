"""Outside-game bonus soul supply; no priority or threshold scheduling here."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from foursouls.cards.bonus_souls import get_bonus_soul_def
from foursouls.engine.rng import RNG
from foursouls.model.refs import CardRef, PlayerId


def validate_bonus_soul_supply(cards: Sequence[CardRef]) -> None:
    """Reject invalid Base V2 supplies before any RNG or zone mutation."""
    if not cards:
        return
    if len(cards) != 3:
        raise ValueError("Base V2 bonus souls require exactly three cards")
    for ref in cards:
        get_bonus_soul_def(ref.card_id)
    if len({ref.instance_id for ref in cards}) != len(cards):
        raise ValueError("Duplicate bonus soul instance")
    if len({ref.card_id for ref in cards}) != len(cards):
        raise ValueError("Duplicate bonus soul definition")


@dataclass(slots=True)
class BonusSoulZone:
    """Physical ownership only while active or retired.

    The selected tuple is an identity index, never a second owning location.
    A claimed card is owned by a player's soul area, not this zone. The caller
    must validate its current player/zone incarnation before retiring it.
    """

    _selected: tuple[CardRef, ...] = ()
    _active: list[CardRef] = field(default_factory=list)
    _retired: list[CardRef] = field(default_factory=list)

    @classmethod
    def from_supply(cls, cards: Sequence[CardRef], rng: RNG) -> BonusSoulZone:
        validate_bonus_soul_supply(cards)
        selected = list(cards)
        if selected:
            rng.shuffle(selected)
        return cls(tuple(selected), selected)

    @property
    def active(self) -> tuple[CardRef, ...]:
        return tuple(self._active)

    @property
    def retired(self) -> tuple[CardRef, ...]:
        return tuple(self._retired)

    def claim(self, ref: CardRef) -> bool:
        """Detach an exact active physical card once, for a validated grant."""
        if ref not in self._active:
            return False
        self._active.remove(ref)
        return True

    def retire_claimed(self, ref: CardRef) -> bool:
        """Accept only a previously claimed exact card; never reactivate it."""
        if ref not in self._selected or ref in self._active or ref in self._retired:
            return False
        self._retired.append(ref)
        return True


@dataclass(frozen=True, slots=True)
class BonusSoulMetrics:
    """Post-commit snapshot of one player's public resources."""

    cents: int
    hand_size: int
    guppy_items: int


def eligible_bonus_souls(
    zone: BonusSoulZone, metrics: BonusSoulMetrics
) -> tuple[CardRef, ...]:
    """Identify all currently active souls reached by one committed seat.

    This is not a turn-order resolver: callers must evaluate immediately after
    the actual committed transition, not after an entire turn or stack item.
    A genuinely simultaneous multi-seat claim requires a separate ruling.
    """
    eligible = []
    for ref in zone.active:
        definition = get_bonus_soul_def(ref.card_id)
        if getattr(metrics, definition.metric) >= definition.threshold:
            eligible.append(ref)
    return tuple(eligible)


def plan_bonus_soul_claims(
    zone: BonusSoulZone,
    snapshots: Sequence[tuple[PlayerId, BonusSoulMetrics]],
) -> tuple[tuple[CardRef, PlayerId], ...]:
    """Plan an atomic batch without inventing a winner for a contested soul."""
    owners: dict[CardRef, PlayerId] = {}
    for seat, metrics in snapshots:
        for ref in eligible_bonus_souls(zone, metrics):
            previous = owners.get(ref)
            if previous is not None and previous != seat:
                raise ValueError(
                    f"Simultaneous bonus-soul claim requires a ruling: {ref}"
                )
            owners[ref] = seat
    return tuple((ref, owners[ref]) for ref in zone.active if ref in owners)
