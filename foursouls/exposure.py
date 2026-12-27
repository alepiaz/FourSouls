"""Count how often each card is offered, obtained and used in a batch.

The protocol is in IMPL_STATUS.md, under "R19 exposure pilot". The counts say what
the bots met and did. They say nothing about the value or the strength of a card.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from itertools import chain
from typing import TYPE_CHECKING, NamedTuple

from foursouls.cards.loot import _LOOT_REGISTRY
from foursouls.cards.monsters import get_monster_def
from foursouls.cards.treasures import TREASURE_REGISTRY
from foursouls.diagnostics import Watcher
from foursouls.engine.events import (
    CombatEntered,
    Event,
    EventEntered,
    MonsterDied,
    MonsterEnteredActiveSlot,
    ShopBought,
)
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    BuyShop,
    Command,
    PlayLoot,
)
from foursouls.model.refs import CardId, CardRef

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.profiles import GameProfile

VERSION = 1


def _offered(action: str) -> tuple[str, ...]:
    return tuple(f"{action}_offered_{unit}" for unit in ("choices", "turns", "stays"))


_HELD = ("obtained", "starting")
_BOUGHT = (*_offered("buy"), "bought_from_shop", "bought_from_deck")
# What is counted for each type of card. A passive treasure has no use to count,
# and nobody chooses an event.
FIELDS = {
    "loot": (*_HELD, *_offered("play"), "played"),
    "treasure": (*_HELD, *_BOUGHT, *_offered("activate"), "activated"),
    "passive_treasure": (*_HELD, *_BOUGHT),
    "monster": (
        "entered",
        *_offered("attack"),
        "attacked_in_slot",
        "attacked_from_deck",
        "defeated",
    ),
    "event": ("entered",),
}
_USES = {
    "play": "played",
    "buy": "bought_from_shop",
    "activate": "activated",
    "attack": "attacked_in_slot",
}


def card_type(card_id: CardId) -> str:
    """Return the type of a registered card, which decides what is counted."""
    if card_id in _LOOT_REGISTRY:
        return "loot"
    treasure = TREASURE_REGISTRY.get(card_id)
    if treasure is not None:
        return "treasure" if treasure.activation_options() else "passive_treasure"
    return "event" if get_monster_def(card_id).is_event else "monster"


class Stay(NamedTuple):
    """One uninterrupted period in which a physical card can be offered."""

    action: str
    place: str  # the seat that holds it, or the entry of a monster in its slot
    ref: CardRef


# An action, then a seat and a physical card, or a slot on the table.
Choice = tuple[str, str, str | int]


def _choice(seat: str, command: Command) -> Choice | None:
    """Return what a command chooses, if it is a card that the player can see."""
    if isinstance(command, PlayLoot):
        return "play", seat, command.card_ref.instance_id
    if isinstance(command, ActivateItem):
        return "activate", seat, command.instance_id
    if isinstance(command, BuyShop):
        return "buy", "", command.slot_index
    if isinstance(command, AttackMonster):
        return "attack", "", command.slot_index
    return None


def _open_stays(game: Game) -> dict[Choice, Stay]:
    """Return every period that is open now, by the choice that would use it."""
    if game.zones is None:
        raise RuntimeError("card counts need the zones of a real game")
    stays: dict[Choice, Stay] = {}
    for seat, player in game.state.players.items():
        for ref in player.hand:
            stays["play", seat, ref.instance_id] = Stay("play", seat, ref)
        for item in player.items:
            ref = item.card_ref
            stays["activate", seat, ref.instance_id] = Stay("activate", seat, ref)
    for index, ref in enumerate(game.zones.shop_slots.slots):
        if ref is not None:
            stays["buy", "", index] = Stay("buy", "", ref)
    for index, monster in enumerate(game.zones.monster_slots.slots):
        if monster is not None:
            entry = str(monster.zone_entry_id)
            stays["attack", "", index] = Stay("attack", entry, monster.card_ref)
    return stays


def _holders(game: Game) -> dict[CardRef, str]:
    """Return who holds each loot card and treasure, also while it is being played."""
    held = {}
    for seat, player in game.state.players.items():
        for ref in chain(player.hand, (item.card_ref for item in player.items)):
            held[ref] = seat
    for item in chain(game.stack.items(), game.resolving_items()):
        if item.metadata.physical_card_ref is not None:
            held[item.metadata.physical_card_ref] = item.controller_id
    return held


class Exposure(Watcher):
    """Add up the counts of the games that it watches, one after the other."""

    def __init__(self, profile: GameProfile) -> None:
        self._counts: dict[CardId, Counter[str]] = {}
        # A card of these decks that never appears still has its line of zeros.
        for card_id, _ in (*profile.loot, *profile.treasure, *profile.monster):
            self._counts[card_id] = Counter()
        self._holders: dict[CardRef, str] = {}
        self._offered: set[Stay] = set()  # the open stays with an offer so far
        # The last turn in which each action was offered for a physical card. It
        # outlives a stay, because a card can leave and come back in one turn.
        self._last_turn: dict[tuple[str, CardRef], int] = {}
        self._chosen: Stay | None = None

    def start(self, game: Game) -> None:
        self._offered = set()
        self._last_turn = {}
        self._holders = _holders(game)
        for ref in self._holders:
            self._add(ref.card_id, "obtained", "starting")
        self._chosen = None
        self._count_events(game.log.events)

    def before(self, game: Game, legal: Sequence[Command], command: Command) -> None:
        seat = game.acting_seat
        turn = game.state.turn_number
        stays = _open_stays(game)
        # Several commands for one card, such as its targets, are one offer.
        offers = {
            choice: stays[choice] for cmd in legal if (choice := _choice(seat, cmd))
        }
        for stay in offers.values():
            choices, turns, periods = _offered(stay.action)
            self._add(stay.ref.card_id, choices)
            if self._last_turn.get((stay.action, stay.ref)) != turn:
                self._add(stay.ref.card_id, turns)
            if stay not in self._offered:
                self._add(stay.ref.card_id, periods)
            self._last_turn[stay.action, stay.ref] = turn
            self._offered.add(stay)
        chosen = _choice(seat, command)
        self._chosen = stays[chosen] if chosen else None

    def after(self, game: Game, events: Sequence[Event]) -> None:
        if self._chosen is not None:
            self._add(self._chosen.ref.card_id, _USES[self._chosen.action])
        self._count_events(events)
        holders = _holders(game)
        for ref, seat in holders.items():
            if self._holders.get(ref) != seat:
                self._add(ref.card_id, "obtained")
        self._holders = holders
        self._offered.intersection_update(_open_stays(game).values())

    def cards(self) -> dict[str, dict]:
        """Return every count of every card, with zeros."""
        cards = {}
        for card_id, counts in self._counts.items():
            kind = card_type(card_id)
            cards[card_id] = {
                "type": kind,
                **{field: counts[field] for field in FIELDS[kind]},
            }
        return cards

    def _add(self, card_id: str | None, *fields: str) -> None:
        self._counts.setdefault(CardId(str(card_id)), Counter()).update(fields)

    def _count_events(self, events: Iterable[Event]) -> None:
        for event in events:
            if isinstance(event, (MonsterEnteredActiveSlot, EventEntered)):
                self._add(event.card_ref.card_id, "entered")
            elif isinstance(event, MonsterDied):
                self._add(event.card_ref.card_id, "defeated")
            elif isinstance(event, ShopBought) and event.slot_index is None:
                self._add(event.card_ref.card_id, "bought_from_deck")
            elif isinstance(event, CombatEntered) and self._chosen is None:
                # The attack was declared against the unseen top card of the deck.
                self._add(event.monster_id, "attacked_from_deck")


def add_up(parts: Iterable[dict[str, dict]]) -> dict[str, dict]:
    """Join the counts of batches that were played with the same configuration."""
    total: dict[str, dict] = {}
    for cards in parts:
        for card_id, card in cards.items():
            known = total.setdefault(card_id, dict.fromkeys(card, 0))
            for field, value in card.items():
                known[field] = value if field == "type" else known[field] + value
    return total
