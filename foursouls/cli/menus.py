"""Presentation-only grouping and menus for exact offered commands."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from foursouls.engine.observation import ActionView, CardView, Observation
from foursouls.model.refs import InstanceId


@dataclass(frozen=True, slots=True)
class MenuOption:
    label: str
    children: tuple[MenuOption, ...] = ()
    action: ActionView | None = None


_CATEGORIES = {
    "PLAY_LOOT": "Play loot",
    "ACTIVATE_ITEM": "Activate an item",
    "ACTIVATE_CHARACTER_ABILITY": "Activate character",
    "DECLARE_PURCHASE": "Declare purchase",
    "BUY_SHOP": "Buy",
    "BUY_TREASURE_DECK": "Buy",
    "DECLARE_ATTACK": "Declare attack",
    "ATTACK_MONSTER": "Attack",
    "ATTACK_MONSTER_DECK": "Attack",
    "PLACE_REVEALED_MONSTER": "Place revealed monster",
    "CHOOSE_TARGET": "Answer decision",
    "DECLINE_DECISION": "Answer decision",
    "END_TURN": "End turn",
    "PASS": "Pass priority",
}


def group_cards(
    actions: tuple[ActionView, ...], cards: tuple[CardView, ...]
) -> tuple[tuple[CardView, ...], ...]:
    groups: dict[tuple, list[CardView]] = {}
    for card in cards:
        eligible = tuple(
            (action.ability, getattr(action.command, "target", None))
            for action in actions
            if action.source_id == card.ref.instance_id
        )
        key = (
            card.ref.card_id or card.ref.instance_id,
            card.charged,
            card.eternal,
            card.counters,
            card.instructions,
            eligible,
        )
        groups.setdefault(key, []).append(card)
    return tuple(tuple(group) for group in groups.values())


def _leaf(action: ActionView) -> MenuOption:
    return MenuOption(action.target_label or action.description, action=action)


def _ability_menu(actions: tuple[ActionView, ...]) -> tuple[MenuOption, ...]:
    if actions[0].ability is None:
        return tuple(map(_leaf, actions))
    groups: dict[str | None, list[ActionView]] = {}
    for action in actions:
        groups.setdefault(action.ability, []).append(action)
    labels = {
        ability: options[0].ability_label or str(ability)
        for ability, options in groups.items()
    }
    counts = Counter(labels.values())
    return tuple(
        _ability_option(
            label if counts[label] == 1 else f"{label} [{ability}]",
            groups[ability],
        )
        for ability, label in labels.items()
    )


def _ability_option(label: str, options: list[ActionView]) -> MenuOption:
    first = options[0]
    if len(options) == 1:
        target = f" → {first.target_label}" if first.target_label else ""
        return MenuOption(label + target, action=first)
    return MenuOption(label, tuple(map(_leaf, options)))


def _card_option(label: str, actions: tuple[ActionView, ...]) -> MenuOption:
    choices = _ability_menu(actions)
    if len(choices) != 1:
        return MenuOption(label, choices)
    choice = choices[0]
    if actions[0].ability is not None:
        label = f"{label} — {choice.label}"
    elif actions[0].target_label:
        label = f"{label} → {actions[0].target_label}"
    return MenuOption(label, choice.children, choice.action)


def copy_numbers(view: Observation) -> dict[InstanceId, int]:
    """Number same-design copies within each visible zone.

    Menus, inspection and item target labels share this numbering, so a copy
    keeps one number whatever its charge, counters or offered actions.
    """
    zones = (
        view.hand,
        *(zone for player in view.players for zone in (player.items, player.souls)),
        *(player.curses for player in view.players),
    )
    numbers: dict[InstanceId, int] = {}
    for zone in zones:
        designs = Counter(card.ref.card_id for card in zone)
        seen: Counter = Counter()
        for card in zone:
            if designs[card.ref.card_id] > 1:
                seen[card.ref.card_id] += 1
                numbers[card.ref.instance_id] = seen[card.ref.card_id]
    return numbers


def _copy_menu(
    cards: tuple[CardView, ...],
    actions: tuple[ActionView, ...],
    debug: bool = False,
    numbers: dict[InstanceId, int] | None = None,
) -> MenuOption:
    choices = {
        card.ref.instance_id: tuple(
            a for a in actions if a.source_id == card.ref.instance_id
        )
        for card in cards
    }
    if len(cards) == 1:
        card = cards[0]
        return _card_option(card.name, choices[card.ref.instance_id])
    return MenuOption(
        f"{cards[0].name} \u00d7{len(cards)}",
        tuple(
            _card_option(
                f"copy {(numbers or {}).get(card.ref.instance_id, index)}"
                + (f" [{card.ref.instance_id}]" if debug else ""),
                choices[card.ref.instance_id],
            )
            for index, card in enumerate(cards, 1)
        ),
    )


def build_menu(view: Observation, *, debug: bool = False) -> tuple[MenuOption, ...]:
    categories: dict[str, list[ActionView]] = {}
    for action in view.actions:
        key = action.command.kind
        categories.setdefault(_CATEGORIES.get(key, key), []).append(action)
    menu = tuple(
        _category(view, label, tuple(entries), debug)
        for label, entries in categories.items()
    )
    return tuple(map(_debug_option, menu)) if debug else menu


def _debug_option(option: MenuOption) -> MenuOption:
    """Append the exact offered command key, only in debug presentation."""
    if option.action is not None:
        return MenuOption(f"{option.label} [{option.action.key}]", action=option.action)
    return MenuOption(option.label, tuple(map(_debug_option, option.children)))


def _category(
    view: Observation, label: str, actions: tuple[ActionView, ...], debug: bool = False
) -> MenuOption:
    sources = {action.source_id for action in actions}
    children = (
        tuple(map(_leaf, actions))
        if sources == {None}
        else _cards_menu(view, actions, sources, debug)
    )
    if sources == {None} and len(children) == 1 and children[0].action is not None:
        return children[0]
    return MenuOption(label, children)


def _cards_menu(
    view: Observation,
    actions: tuple[ActionView, ...],
    sources: set[InstanceId | None],
    debug: bool = False,
) -> tuple[MenuOption, ...]:
    cards = (
        *view.hand,
        *(card for player in view.players for card in player.items),
    )
    matching = tuple(card for card in cards if card.ref.instance_id in sources)
    matched_ids = {card.ref.instance_id for card in matching}
    numbers = copy_numbers(view)
    return (
        *(
            _copy_menu(group, actions, debug, numbers)
            for group in group_cards(actions, matching)
        ),
        *(_leaf(action) for action in actions if action.source_id not in matched_ids),
    )
