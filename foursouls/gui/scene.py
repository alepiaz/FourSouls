"""Turn one seat's Observation into the text and places that a client draws.

The result holds only strings, numbers and lists, so a client needs no game code.
An action is named by its position in the offered list, never by an internal ID.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field

from foursouls.cli.render import (
    card_status,
    combat_preview_rows,
    current_card_state,
    render_events,
    render_inspection,
    stack_entry_name,
    stack_target,
)
from foursouls.engine.events import Event, GameWon
from foursouls.engine.observation import (
    DAMAGE_KINDS,
    ActionView,
    CardView,
    MonsterView,
    Observation,
    PileView,
    PlayerView,
    StackView,
)
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonsterDeck,
    BuyTreasureDeck,
    ChooseTarget,
    Command,
    PlayLoot,
)
from foursouls.model.refs import InstanceId, PlayerId
from foursouls.model.rolls import RollView
from foursouls.model.target import (
    ItemVoteTarget,
    MonsterTarget,
    PlayerTarget,
    RollTarget,
    ShopItemTarget,
    StackItemTarget,
)


@dataclass(frozen=True, slots=True)
class Spot:
    """Something on the table: a card, a pile or an entry of the stack."""

    place: str
    name: str
    note: str = ""
    details: str = ""


@dataclass(frozen=True, slots=True)
class Seat:
    place: str
    name: str
    roles: str
    stats: str
    active: bool
    you: bool
    cards: tuple[Spot, ...]


@dataclass(frozen=True, slots=True)
class Offer:
    """One offered action, and where on the table it can be chosen.

    ``at`` is the first place to choose and ``to`` the target after it. Either is
    empty when the table shows no such place, and then the list still has it.
    """

    number: int
    kind: str
    text: str
    at: str = ""
    to: str = ""


@dataclass(frozen=True, slots=True)
class Scene:
    revision: int
    you: str
    your_turn: bool
    status: str
    outcome: str
    players: tuple[Seat, ...]
    hand: tuple[Spot, ...]
    monsters: tuple[Spot, ...]
    shop: tuple[Spot, ...]
    piles: tuple[Spot, ...]
    others: tuple[Spot, ...]
    stack: tuple[Spot, ...]
    notes: tuple[str, ...]  # dice, combat preview and votes in progress
    question: str
    limit: str
    offers: tuple[Offer, ...]
    happened: tuple[str, ...] = field(default=())

    def as_dict(self) -> dict:
        return asdict(self)


def draw(
    view: Observation, revision: int, *, pending: tuple[RollView, ...] = ()
) -> Scene:
    """Draw a view. ``pending`` names dice that ended before it was taken."""
    places = _card_places(view)
    decision = view.decision
    return Scene(
        revision=revision,
        you=view.viewer,
        your_turn=view.acting == view.viewer and not view.game_over,
        status=(
            f"Turn {view.turn}, {view.phase.value} phase. "
            f"Active player: {view.active}. Priority: {view.priority}. "
            f"To act now: {view.acting}."
        ),
        outcome=_outcome(view),
        players=tuple(
            _seat(view, player, index) for index, player in enumerate(view.players)
        ),
        hand=_spots("hand", view, view.hand),
        monsters=tuple(_monster(view, monster) for monster in view.monsters),
        shop=tuple(_card(view, f"shop:{slot}", card) for slot, card in view.shop),
        piles=tuple(map(_pile, view.piles)),
        others=_others(view),
        stack=tuple(
            _entry(view, entry, index) for index, entry in enumerate(view.stack)
        )[::-1],
        notes=_notes(view),
        question=decision.prompt if decision else "",
        limit=(
            f"Choose {decision.max_choices} of {decision.options}. "
            + ("You can decline." if decision.optional else "You cannot decline.")
            if decision
            else ""
        ),
        offers=tuple(
            _offer(view, action, number, places)
            for number, action in enumerate(view.actions)
        ),
        happened=_happened(view, pending),
    )


def _spots(zone: str, view: Observation, cards: tuple[CardView, ...]) -> tuple:
    return tuple(
        _card(view, f"{zone}:{index}", card) for index, card in enumerate(cards)
    )


def _card(view: Observation, place: str, card: CardView) -> Spot:
    details = render_inspection(card, current_card_state(view, card))
    return Spot(place, card.name, card_status(card).strip(" []"), details)


def _player_cards(player: PlayerView) -> tuple[CardView, ...]:
    character = (player.character,) if player.character else ()
    return (*character, *player.items, *player.souls, *player.curses)


def _seat(view: Observation, player: PlayerView, index: int) -> Seat:
    roles = (
        ("active player", view.active),
        ("has priority", view.priority),
        ("to act now", view.acting),
    )
    return Seat(
        f"player:{index}",
        player.seat,
        ", ".join(role for role, seat in roles if seat == player.seat),
        (
            f"HP {player.hp}/{player.max_hp}, attack "
            f"{player.attack + player.attack_bonus}, {player.cents}¢, "
            f"souls {player.soul_total}, loot in hand {player.hand_size}"
        ),
        player.seat == view.active,
        player.seat == view.viewer,
        _spots(f"seat{index}", view, _player_cards(player)),
    )


def _monster(view: Observation, monster: MonsterView) -> Spot:
    place = f"monster:{monster.slot}"
    details = _card(view, place, monster.card).details
    if monster.is_event:
        return Spot(place, monster.card.name, "event", details)
    note = (
        f"HP {monster.hp}/{monster.max_hp}, "
        f"attack {monster.attack + monster.attack_bonus}, "
        f"evasion {monster.evade + monster.evade_bonus}"
    )
    return Spot(place, monster.card.name, note, details)


def _pile(pile: PileView) -> Spot:
    discard = ", ".join(card.name for card in pile.discard) or "empty"
    top = f"\nTop of the deck: {pile.private_top.name}" if pile.private_top else ""
    return Spot(
        f"pile:{pile.name.lower()}",
        f"{pile.name} deck",
        f"{pile.size} cards, {len(pile.discard)} discarded",
        f"{pile.name} discard: {discard}{top}",
    )


def _others(view: Observation) -> tuple[Spot, ...]:
    revealed = (view.revealed_monster,) if view.revealed_monster else ()
    return (
        *_spots("revealed", view, revealed),
        *_spots("bonus", view, view.bonus_souls),
        *_spots("outside", view, view.retired),
    )


def _entry(view: Observation, entry: StackView, index: int) -> Spot:
    """Say in one sentence what an entry is, from its typed fields only."""
    targets = ", ".join(stack_target(view, target) for target in entry.targets)
    if not targets and entry.kind in DAMAGE_KINDS:
        targets = "no one, it no longer applies"
    state = "resolving now" if entry.resolving else "waiting"
    name = stack_entry_name(entry)
    return Spot(
        f"stack:{index}",
        f"{entry.controller}: {name}" + (f" → {targets}" if targets else ""),
        f"{entry.kind.value.replace('_', ' ')}, {state}",
        "\n".join(
            (
                *((f"Chosen: {entry.mode}",) if entry.mode else ()),
                render_inspection(entry.source) if entry.source else name,
            )
        ),
    )


def _notes(view: Observation) -> tuple[str, ...]:
    rolls = tuple(
        f"{die.roller}'s {die.category.value.replace('_', '-')} roll: {die.value}"
        + (f" (initially {die.initial_value})" if die.changes else "")
        for die in view.rolls
    )
    preview = combat_preview_rows(view.combat_preview)
    return (*rolls, *(row.strip() for row in preview[1:]), *_lines(view.item_ballots))


def _happened(view: Observation, pending: tuple[RollView, ...]) -> tuple[str, ...]:
    events = tuple(event for event in view.events if event not in view.item_ballots)
    return _lines(events, (*pending, *view.rolls))


def _lines(
    events: Sequence[Event], pending: tuple[RollView, ...] = ()
) -> tuple[str, ...]:
    text = render_events(events, pending=pending)
    return tuple(line.strip().removeprefix("> ") for line in text.splitlines() if line)


def _outcome(view: Observation) -> str:
    if not view.game_over:
        return ""
    winners = [str(e.player_id) for e in view.events if isinstance(e, GameWon)]
    if len(winners) > 1:
        return f"Game over. Tie between {', '.join(winners)}."
    return f"Game over. {winners[0]} wins!" if winners else "Game over."


# ─── Where each action can be chosen ──────────────────────────────────────────


def _card_places(view: Observation) -> dict[InstanceId, str]:
    """Find each visible card that an action can name by its identity."""
    zones = {
        "hand": view.hand,
        **{f"seat{i}": _player_cards(p) for i, p in enumerate(view.players)},
    }
    return {
        card.ref.instance_id: f"{zone}:{index}"
        for zone, cards in zones.items()
        for index, card in enumerate(cards)
    }


def _offer(
    view: Observation, action: ActionView, number: int, places: dict[InstanceId, str]
) -> Offer:
    command = action.command
    target = _target_place(view, getattr(command, "target", None), places)
    kind = command.kind
    if isinstance(command, ChooseTarget):
        return Offer(number, kind, action.target_label or action.description, target)
    source = places.get(action.source_id, "") if action.source_id else ""
    if isinstance(command, (PlayLoot, ActivateItem)):
        return Offer(number, kind, action.description, source, target)
    return Offer(number, kind, action.description, _own_place(view, command))


def _own_place(view: Observation, command: Command) -> str:
    """Find the place of an action that names a slot, a deck or the character."""
    if isinstance(command, AttackMonsterDeck):
        return "pile:monster"
    if isinstance(command, BuyTreasureDeck):
        return "pile:treasure"
    if isinstance(command, ActivateCharacterAbility):
        return f"seat{_seat_index(view, view.viewer)}:0"
    slot = getattr(command, "slot_index", None)
    if slot is None:
        return ""
    if command.kind == "BUY_SHOP":
        return f"shop:{slot}"
    filled = {monster.slot for monster in view.monsters}
    return f"monster:{slot}" if slot in filled else ""


def _seat_index(view: Observation, seat: PlayerId) -> int:
    return next(i for i, player in enumerate(view.players) if player.seat == seat)


def _target_place(
    view: Observation, target: object, places: dict[InstanceId, str]
) -> str:
    if isinstance(target, ItemVoteTarget):
        target = target.item
    if isinstance(target, PlayerTarget):
        return f"player:{_seat_index(view, target.player_id)}"
    if isinstance(target, MonsterTarget):
        return f"monster:{target.slot_index}"
    if isinstance(target, ShopItemTarget):
        return f"shop:{target.slot_index}"
    if isinstance(target, (StackItemTarget, RollTarget)):
        ids = [entry.stack_id for entry in view.stack]
        return f"stack:{ids.index(target.stack_id)}" if target.stack_id in ids else ""
    card = getattr(target, "card_ref", None)
    return places.get(card.instance_id, "") if card is not None else ""
