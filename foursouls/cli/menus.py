"""Presentation-only grouping and menus for exact offered commands."""

from __future__ import annotations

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
    "BUY_SHOP": "Buy from the shop",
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
    return tuple(
        MenuOption(
            options[0].ability_label or str(ability),
            tuple(map(_leaf, options)),
        )
        for ability, options in groups.items()
    )


def _copy_menu(
    cards: tuple[CardView, ...], actions: tuple[ActionView, ...]
) -> MenuOption:
    choices = {
        card.ref.instance_id: tuple(
            a for a in actions if a.source_id == card.ref.instance_id
        )
        for card in cards
    }
    if len(cards) == 1:
        return MenuOption(
            cards[0].name, _ability_menu(choices[cards[0].ref.instance_id])
        )
    return MenuOption(
        f"{cards[0].name} \u00d7{len(cards)}",
        tuple(
            MenuOption(
                str(card.ref.instance_id), _ability_menu(choices[card.ref.instance_id])
            )
            for card in cards
        ),
    )


def build_menu(view: Observation) -> tuple[MenuOption, ...]:
    categories: dict[str, list[ActionView]] = {}
    for action in view.actions:
        key = action.command.kind
        categories.setdefault(_CATEGORIES.get(key, key), []).append(action)
    return tuple(
        _category(view, label, tuple(entries)) for label, entries in categories.items()
    )


def _category(
    view: Observation, label: str, actions: tuple[ActionView, ...]
) -> MenuOption:
    sources = {action.source_id for action in actions}
    children = (
        tuple(map(_leaf, actions))
        if sources == {None}
        else _cards_menu(view, actions, sources)
    )
    if len(children) == 1 and children[0].action is not None:
        return children[0]
    return MenuOption(label, children)


def _cards_menu(
    view: Observation, actions: tuple[ActionView, ...], sources: set[InstanceId | None]
) -> tuple[MenuOption, ...]:
    cards = (
        *view.hand,
        *(card for player in view.players for card in player.items),
    )
    matching = tuple(card for card in cards if card.ref.instance_id in sources)
    matched_ids = {card.ref.instance_id for card in matching}
    return (
        *(_copy_menu(group, actions) for group in group_cards(actions, matching)),
        *(_leaf(action) for action in actions if action.source_id not in matched_ids),
    )
