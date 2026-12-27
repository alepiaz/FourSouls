"""Terminal input and navigation for viewer snapshots."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from foursouls.cards.characters import get_character_def
from foursouls.cards.names import pretty_name
from foursouls.cli.menus import build_menu, copy_numbers
from foursouls.cli.render import (
    current_card_state,
    render_board,
    render_events,
    render_inspection,
)
from foursouls.hosting import deck_name

if TYPE_CHECKING:
    from foursouls.engine.events import Event
    from foursouls.engine.observation import (
        ActionView,
        CardView,
        Observation,
        PlayerView,
    )
    from foursouls.model.refs import CardId, InstanceId, PlayerId
    from foursouls.model.rolls import RollView


def display_board(view: Observation, *, debug: bool = False) -> None:
    print(render_board(view, debug=debug))


def display_events(
    events: Sequence[Event], *, debug: bool = False, pending: Sequence[RollView] = ()
) -> None:
    text = render_events(events, debug=debug, pending=pending)
    if text:
        print(text)


def _select(labels: tuple[str, ...], controls: tuple[str, ...]) -> int | str:
    while True:
        for index, label in enumerate(labels, start=1):
            print(f"  {index}. {label}")
        print(
            "  "
            + " | ".join(
                f"{key} {name}"
                for key, name in zip(
                    controls, ("back", "inspect", "quit"), strict=False
                )
            )
        )
        try:
            raw = input("> ").strip().lower()
        except EOFError:
            return "q"
        if raw in controls or raw == "q":
            return raw
        index = _menu_index(raw, len(labels))
        if index is not None:
            return index
        print("Choose one of the listed options.")


def _menu_index(raw: str, size: int) -> int | None:
    if not (raw.isascii() and raw.isdigit() and len(raw) <= len(str(size))):
        return None
    index = int(raw) - 1
    return index if 0 <= index < size else None


def _player_cards(player: PlayerView) -> tuple[CardView, ...]:
    character = (player.character,) if player.character else ()
    return (*character, *player.items, *player.souls, *player.curses)


def _stack_sources(view: Observation) -> tuple[CardView, ...]:
    """List each physical source card once, even if it sourced several entries."""
    sources: dict[InstanceId, CardView] = {}
    for entry in view.stack:
        if entry.source is not None:
            sources.setdefault(entry.source.ref.instance_id, entry.source)
    return tuple(sources.values())


def _inspection_sections(
    view: Observation,
) -> tuple[tuple[str, tuple[CardView, ...]], ...]:
    sections = [("Your loot", view.hand)]
    sections.extend((player.seat, _player_cards(player)) for player in view.players)
    sections.extend(
        (f"Monster slot {m.slot + 1}", (m.card, *m.covered)) for m in view.monsters
    )
    sections.append(("Shop", tuple(card for _, card in view.shop)))
    sections.append(("Bonus souls", view.bonus_souls))
    sections.append(("Stack", _stack_sources(view)))
    if view.revealed_monster:
        sections.append(("Revealed monster", (view.revealed_monster,)))
    sections.extend((f"{pile.name} discard", pile.discard) for pile in view.piles)
    return tuple((name, cards) for name, cards in sections if cards)


def _card_choices(
    cards: tuple[CardView, ...], debug: bool, numbers: dict[InstanceId, int]
) -> tuple[str, ...]:
    labels = []
    for card in cards:
        same = [other for other in cards if other.name == card.name]
        # Zone numbering matches menus and target labels; other sections,
        # such as covered monsters, number within the section.
        number = numbers.get(card.ref.instance_id, same.index(card) + 1)
        copy = f" (copy {number})" if len(same) > 1 else ""
        internal = f" [{card.ref.instance_id}]" if debug else ""
        labels.append(f"{card.name}{copy}{internal}")
    return tuple(labels)


def _inspect(view: Observation, debug: bool = False) -> bool:
    sections = _inspection_sections(view)
    while True:
        section = _select(tuple(name for name, _ in sections), ("b",))
        if isinstance(section, str):
            return section != "q"
        name, cards = sections[section]
        while True:
            print(name)
            selected = _select(_card_choices(cards, debug, copy_numbers(view)), ("b",))
            if selected == "q":
                return False
            if isinstance(selected, str):
                break
            card = cards[selected]
            print(render_inspection(card, current_card_state(view, card), debug=debug))


def prompt_action(view: Observation, *, debug: bool = False) -> ActionView | None:
    """Navigate a stable view until an offered command is chosen or the user quits."""
    path = [build_menu(view, debug=debug)]
    while True:
        menu = path[-1]
        selected = _select(tuple(option.label for option in menu), ("b", "i", "q"))
        if selected == "q":
            return None
        if selected == "b":
            if len(path) > 1:
                path.pop()
        elif selected == "i":
            if not _inspect(view, debug):
                return None
        elif isinstance(selected, int):
            option = menu[selected]
            if option.action is not None:
                return option.action
            path.append(option.children)


def handoff(seat: PlayerId) -> bool:
    """Clear the prior private presentation before asking the next seat to proceed."""
    clear_private_view()
    try:
        return (
            input(
                f"Pass the terminal to {seat}. Press Enter when ready, or q to quit. "
            )
            .strip()
            .lower()
            != "q"
        )
    except EOFError:
        return False


def clear_private_view() -> None:
    print("\x1b[2J\x1b[3J\x1b[H", end="", flush=True)


def prompt_num_players(min_: int = 1, max_: int = 4) -> int:
    """Ask how many players will play (validated)."""
    while True:
        raw = input(f"Number of players ({min_}–{max_}): ").strip()
        if raw.isdigit():
            n = int(raw)
            if min_ <= n <= max_:
                return n
        print(f"  Please enter a number between {min_} and {max_}.")


def prompt_player_name(index: int, default: str) -> str:
    """Ask for a player name, accepting the default on blank input."""
    raw = input(f"  Player {index + 1} name [{default}]: ").strip()
    return raw if raw else default


def _prompt_number(title: str, options: Sequence[str]) -> int:
    """Ask for one of the numbered options, and take the first on blank input."""
    print(title)
    for number, option in enumerate(options, start=1):
        print(f"  {number}. {option}")
    while True:
        raw = input(f"  Your choice (1-{len(options)}) [1]: ").strip()
        index = _menu_index(raw or "1", len(options))
        if index is not None:
            return index
        print(f"  Please enter a number between 1 and {len(options)}.")


def prompt_deck(profile_ids: Sequence[str]) -> str:
    """Ask which cards to play with."""
    names = [deck_name(profile_id) for profile_id in profile_ids]
    return profile_ids[_prompt_number("Cards:", names)]


def prompt_character(seat: str, characters: Sequence[CardId]) -> CardId:
    """Ask a person for one of the characters that are left."""
    names = [
        f"{pretty_name(card_id)} ({pretty_name(item)})"
        for card_id in characters
        for item in (get_character_def(card_id).starting_eternal,)
    ]
    return characters[_prompt_number(f"  Character of {seat}:", names)]


def prompt_bot(seat: str, bots: Sequence[str]) -> str | None:
    """Ask who plays a seat. None means a person, also on blank input."""
    options = ", ".join(("human", *bots))
    while True:
        raw = input(f"  Who plays {seat}? ({options}) [human]: ").strip().lower()
        if raw in ("", "human"):
            return None
        if raw in bots:
            return raw
        print(f"  Please enter one of: {options}.")


def prompt_seed() -> int:
    """Ask for an RNG seed (blank → 0)."""
    raw = input("RNG seed (blank = 0): ").strip()
    if raw.lstrip("-").isdigit():
        return int(raw)
    return 0
