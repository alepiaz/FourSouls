"""Count the complete Base Game V2 designs and check the list behind the count.

    python scripts/card_coverage.py

It prints the number and the designs that are missing. It fails when the list in
scripts/base-game-v2.yaml no longer matches the registered cards and the tests.
"""

import ast
import re
import sys
from collections import Counter
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY  # noqa: E402
from foursouls.cards.characters import _REGISTRY as CHARACTERS  # noqa: E402
from foursouls.cards.loot import _LOOT_REGISTRY as LOOT  # noqa: E402
from foursouls.cards.monsters import _REGISTRY as MONSTERS  # noqa: E402
from foursouls.cards.treasures import TREASURE_REGISTRY  # noqa: E402

LIST = ROOT / "scripts/base-game-v2.yaml"
PUBLIC_TESTS = ROOT / "tests/acceptance"
DESIGNS = 287


class Design(BaseModel):
    """One design: without a card it is not in the game yet."""

    model_config = ConfigDict(extra="forbid")
    card: str | None = None
    tests: list[str] = []
    gap: str | None = None


class CardList(BaseModel):
    model_config = ConfigDict(extra="forbid")
    complete: int
    designs: dict[str, Design | None]
    outside: dict[str, str]


def load(path=LIST):
    text = path.read_text(encoding="utf-8")
    # YAML keeps only the last of two equal keys, so look for them in the text.
    names = re.findall(r"^  (b2-\w+):", text, re.MULTILINE)
    for name, count in Counter(names).items():
        if count > 1:
            raise ValueError(f"{name} is listed twice")
    return CardList.model_validate(yaml.safe_load(text))


def registered_cards():
    registries = (CHARACTERS, LOOT, MONSTERS, TREASURE_REGISTRY, BONUS_SOUL_REGISTRY)
    return {str(card) for registry in registries for card in registry}


def starting_items():
    return {
        str(card): str(definition.starting_eternal)
        for card, definition in CHARACTERS.items()
        if definition.starting_eternal is not None
    }


def public_tests(folder=PUBLIC_TESTS):
    """Return every test function as ``test_file.py::test_name``."""
    return {
        f"{path.name}::{node.name}"
        for path in folder.glob("test_*.py")
        for node in ast.parse(path.read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    }


def complete_designs(cards):
    return {
        name: design
        for name, design in cards.designs.items()
        if design is not None and design.card is not None and design.gap is None
    }


def problems(cards, registered, items, tests):
    """Return what is wrong with the list, one line for each problem."""
    found = []
    if len(cards.designs) != DESIGNS:
        found.append(f"The list has {len(cards.designs)} designs instead of {DESIGNS}")
    for name, design in cards.designs.items():
        if design is None:
            continue
        if design.card is None:
            found.append(f"{name} has tests or a gap, but no card")
        elif design.card not in registered:
            found.append(f"{name}: the card {design.card} is not registered")
        if bool(design.tests) == bool(design.gap):
            found.append(f"{name} needs either its public tests or its gap")
        found += [
            f"{name}: tests/acceptance has no {test}"
            for test in design.tests
            if test not in tests
        ]

    linked = [d.card for d in cards.designs.values() if d is not None and d.card]
    linked += cards.outside
    found += [f"{card} is listed twice" for card, n in Counter(linked).items() if n > 1]
    found += [
        f"{card} is registered, but the list does not name it"
        for card in sorted(registered - set(linked))
    ]
    found += [
        f"{card} is listed as outside the designs, but is not registered"
        for card in sorted(set(cards.outside) - registered)
    ]

    complete = complete_designs(cards)
    ready = {design.card for design in complete.values()}
    found += [
        f"{name} cannot be complete before its starting item {items[design.card]}"
        for name, design in complete.items()
        if design.card in items and items[design.card] not in ready
    ]
    if len(complete) != cards.complete:
        found.append(
            f"{len(complete)} designs are complete, but the list expects "
            f"{cards.complete}"
        )
    return found


def report(cards):
    complete = complete_designs(cards)
    partial = {
        name: design
        for name, design in cards.designs.items()
        if design is not None and name not in complete
    }
    absent = [name for name, design in cards.designs.items() if design is None]
    share = len(complete) / len(cards.designs)
    return "\n".join(
        [
            f"Base Game V2: {len(complete)} of {len(cards.designs)} designs "
            f"are complete ({share:.1%}).",
            "",
            f"In the game, but not complete ({len(partial)}):",
            *(f"  {name}: {design.gap}" for name, design in partial.items()),
            "",
            f"Not in the game ({len(absent)}):",
            *(f"  {name}" for name in absent),
        ]
    )


def main():
    cards = load()
    print(report(cards))
    found = problems(cards, registered_cards(), starting_items(), public_tests())
    if found:
        raise SystemExit("\n".join(["", "The card list is wrong:", *found]))


if __name__ == "__main__":
    main()
