"""The texts that a client shows, each found by its key.

``en.json`` holds every text. A value is a sentence, or its ``one`` and ``other``
forms, chosen by ``n``. A language is one more file with the same keys. Only
clients read these texts: the engine, its events and its digests never do.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

LANGUAGE = "en"


@cache
def catalog(language: str = LANGUAGE) -> dict[str, str | dict[str, str]]:
    path = Path(__file__).with_name(f"{language}.json")
    return json.loads(path.read_text(encoding="utf-8"))


def text(key: str, **values: object) -> str:
    """Return the text of a key with its values. An unknown key is an error."""
    found = catalog()[key]
    if isinstance(found, dict):
        found = found["one" if values["n"] == 1 else "other"]
    return found.format_map(values)


def word(family: str, value: str) -> str:
    """Name a value that comes from the engine, such as a phase or a stack kind.

    A value without a text shows its own words, because a game must not stop there.
    """
    key = f"{family}.{value}"
    return text(key) if key in catalog() else value.replace("_", " ")
