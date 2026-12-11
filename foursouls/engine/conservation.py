"""Optional physical-card conservation at completed command boundaries.

Only owning locations count. Stack sources/targets, combat references, event
wrappers and subscription identities are aliases, not physical card copies.
Held and retired cards remain part of the physical manifest.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Iterable, Iterator

from foursouls.model.refs import CardRef, InstanceId
from foursouls.model.target import (
    CharacterTarget,
    CurseTarget,
    ItemTarget,
    MonsterTarget,
    SoulTarget,
)

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.model.game_state import GameState


class CardConservationError(AssertionError):
    """A physical instance is missing, duplicated, unexpected or changed."""


LocatedCard = tuple[str, CardRef]


def player_locations(state: GameState) -> Iterator[LocatedCard]:
    for pid, player in state.players.items():
        if player.character is not None:
            yield f"{pid}.character", player.character.card_ref
        for index, item in enumerate(player.items):
            yield f"{pid}.items[{index}]", item.card_ref
        for index, ref in enumerate(player.hand):
            yield f"{pid}.hand[{index}]", ref
        for index, ref in enumerate(player.souls):
            yield f"{pid}.souls[{index}]", ref
        for index, ref in enumerate(player.curses):
            yield f"{pid}.curses[{index}]", ref


def physical_locations(game: Game) -> Iterator[LocatedCard]:
    """Enumerate current authoritative physical locations, with diagnostics."""
    yield from player_locations(game.state)
    zones = game.zones
    if zones is not None:
        yield from _inactive_locations(zones)
        yield from _bonus_soul_locations(zones)
        for name in (
            "loot_deck",
            "loot_discard",
            "treasure_deck",
            "treasure_discard",
            "monster_deck",
            "monster_discard",
        ):
            for index, ref in enumerate(getattr(zones, name).cards):
                yield f"{name}[{index}]", ref
        for index, ref in enumerate(zones.shop_slots.slots):
            if ref is not None:
                yield f"shop_slots[{index}]", ref
        for index, pile in enumerate(zones.shop_slots.covered):
            for depth, ref in enumerate(pile):
                yield f"shop_slots.covered[{index}][{depth}]", ref
        for index, monster in enumerate(zones.monster_slots.slots):
            if monster is not None:
                yield f"monster_slots[{index}]", monster.card_ref
        for index, pile in enumerate(zones.monster_slots.covered):
            for depth, monster in enumerate(pile):
                yield f"monster_slots.covered[{index}][{depth}]", monster.card_ref
    if game.pending_deck_attack is not None:
        yield "pending_deck_attack", game.pending_deck_attack
    for item in (*game.stack.items(), *game.resolving_items()):
        ref = item.metadata.physical_card_ref
        if ref is not None:
            yield f"stack[{item.stack_id}].physical_loot", ref


def _bonus_soul_locations(zones) -> Iterator[LocatedCard]:
    for name, cards in (
        ("active", zones.bonus_souls.active),
        ("retired", zones.bonus_souls.retired),
    ):
        for index, ref in enumerate(cards):
            yield f"bonus_souls.{name}[{index}]", ref


def _inactive_locations(zones) -> Iterator[LocatedCard]:
    for name, pile in (("holding", zones.holding), ("retired", zones.retired)):
        for iid, (_, ref) in pile.items():
            yield f"{name}[{iid}]", ref


@dataclass(frozen=True, slots=True)
class PhysicalCardManifest:
    """Expected physical identities and definitions, derived before setup."""

    cards: tuple[CardRef, ...]

    @classmethod
    def from_locations(cls, locations: Iterable[LocatedCard]) -> PhysicalCardManifest:
        by_id: dict[InstanceId, LocatedCard] = {}
        for location, ref in locations:
            if ref.instance_id in by_id:
                earlier, _ = by_id[ref.instance_id]
                raise CardConservationError(
                    f"duplicate input instance {ref.instance_id!r}: {earlier}, {location}"
                )
            by_id[ref.instance_id] = (location, ref)
        return cls(tuple(ref for _, ref in by_id.values()))

    def assert_game(self, game: Game) -> None:
        expected = {ref.instance_id: ref for ref in self.cards}
        actual: dict[InstanceId, list[LocatedCard]] = defaultdict(list)
        for location, ref in physical_locations(game):
            actual[ref.instance_id].append((location, ref))
        problems = []
        for iid in sorted(expected.keys() - actual.keys()):
            problems.append(f"missing {iid!r} ({expected[iid].card_id})")
        for iid, occurrences in sorted(actual.items()):
            locations = ", ".join(location for location, _ in occurrences)
            if iid not in expected:
                problems.append(f"unexpected {iid!r}: {locations}")
            if len(occurrences) != 1:
                problems.append(f"duplicate {iid!r}: {locations}")
            if iid in expected:
                for location, ref in occurrences:
                    if ref.card_id != expected[iid].card_id:
                        problems.append(
                            f"changed definition {iid!r} at {location}: "
                            f"{expected[iid].card_id!r} -> {ref.card_id!r}"
                        )
        if problems:
            raise CardConservationError(
                "physical card conservation: " + "; ".join(problems)
            )
        _assert_active_bindings(game)


def _assert_active_bindings(game: Game) -> None:
    expected = set()
    if game.zones is not None:
        for index, monster in enumerate(game.zones.monster_slots.slots):
            if monster is None:
                continue
            if monster.zone_entry_id is None:
                raise CardConservationError(
                    f"missing incarnation for {monster.card_ref} in slot {index}"
                )
            expected.add(
                (
                    "monster_slot",
                    MonsterTarget(index, monster.card_ref, monster.zone_entry_id),
                )
            )
    expected.update(_player_bindings(game.state))

    actual = {
        (
            source.zone,
            target
            if isinstance(target, MonsterTarget)
            else replace(target, zone_entry_id=None),
        )
        for source, target in game.zone_identities.active_bindings()
    }
    if actual != expected:
        raise CardConservationError(
            f"active identity mismatch: missing {sorted(map(str, expected - actual))}, "
            f"unexpected {sorted(map(str, actual - expected))}"
        )


def _player_bindings(state: GameState):
    for pid, player in state.players.items():
        if player.character is not None:
            yield "character", CharacterTarget(pid, player.character.card_ref)
        yield from (("item", ItemTarget(pid, item.card_ref)) for item in player.items)
        yield from (("soul", SoulTarget(pid, ref)) for ref in player.souls)
        yield from (("curse", CurseTarget(pid, ref)) for ref in player.curses)
