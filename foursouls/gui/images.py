"""Find the images of the cards in a folder of the player.

The game has no images of its own. An image belongs to the printed ID of a card,
such as ``b2-jawbone``, or to the back of a deck, such as ``back-loot``. Only the
images found here can be served, and each one is named by its ID, never by a path.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Mapping
from pathlib import Path

from foursouls.cards.names import pretty_name
from foursouls.model.refs import CardId
from foursouls.profiles import PLAYABLE, get_profile

MANIFEST = "manifest.csv"
FONT = "font/numbers.ttf"  # optional: the numbers on the cards are written with it
BLANK = "blank.svg"  # a file of the page, for a card without an image
BACKS = ("back-loot", "back-treasure", "back-monster")  # the decks of the table
IDS = re.compile(r"(b2|back)-\w+")  # any other file is not an image of a card

# The printed ID is the name of the card, except here. A test compares every card
# with the list in scripts/base-game-v2.yaml, which is not part of the package.
OTHER_IDS = {
    "DICE_SHARD": "b2-dice_shard_2",
    "DIME": "b2-a_dime",
    "LOOT_COIN": "b2-a_penny",
    "MAGDALENE": "b2-maggy",
    "NICKEL": "b2-a_nickel",
    "SOUL_HEART": "b2-soul_heart_2",
}
# Cards of other editions: Base Game V2 has none, or another one with their name.
OTHER_EDITIONS = {
    "ATTACK_FLY",
    "BONY",
    "DINGA_V1",
    "GAPER",
    "HEADLESS_HORSEMAN",
    "MAMA_MEGA",
    "MULLIBOIL",
    "THE_BLOAT",
}


_FONT_STARTS = (b"\x00\x01\x00\x00", b"OTTO", b"true")


class ImagesError(Exception):
    """A folder or a manifest that cannot be used. The message is for the player."""


def printed_id(card_id: CardId | None) -> str:
    """Return the Base Game V2 ID of a card, or an empty text if it has none."""
    if card_id is None or card_id in OTHER_EDITIONS:
        return ""
    if card_id in OTHER_IDS:
        return OTHER_IDS[card_id]
    return "b2-" + re.sub(r"[^a-z0-9_]", "", card_id.lower())


class CardImages:
    """The images of one folder, by ID. Without a folder every card is a text."""

    def __init__(
        self, files: Mapping[str, Path] | None = None, font: Path | None = None
    ) -> None:
        self._files = files
        self._font = font

    def fit(self, screen: object) -> object:
        """Turn each ``image`` of a screen from an ID to an address of the page."""
        if isinstance(screen, dict):
            return {
                key: self._address(value) if key == "image" else self.fit(value)
                for key, value in screen.items()
            }
        if isinstance(screen, (list, tuple)):
            return [self.fit(value) for value in screen]
        return screen

    def _address(self, name: str) -> str:
        if self._files is None or not name:
            return ""
        return f"image/{name}" if name in self._files else BLANK

    def read(self, name: str) -> tuple[bytes, str] | None:
        """Return the content and the type of an image, or None if there is none."""
        path = (self._files or {}).get(name)
        if path is None:
            return None
        try:
            content = path.read_bytes()
        except OSError:  # taken away after the start
            return None
        kind = _kind(content)
        return (content, kind) if kind else None

    @property
    def has_font(self) -> bool:
        return self._font is not None

    def read_font(self) -> bytes | None:
        """Return the font of the folder, or None if there is none."""
        if self._font is None:
            return None
        try:
            content = self._font.read_bytes()
        except OSError:  # taken away after the start
            return None
        return content if content.startswith(_FONT_STARTS) else None

    def missing(self) -> list[str]:
        """Name the cards that a person can meet, and the decks, without an image."""
        cards = {c for deck in PLAYABLE for c in get_profile(deck).designs()}
        found = self._files or {}
        names = [pretty_name(card) for card in cards if printed_id(card) not in found]
        return [*sorted(names), *(back for back in BACKS if back not in found)]


def find_images(folder: Path) -> CardImages:
    """Match the images that the manifest of a folder lists, also in subfolders."""
    try:
        root = folder.resolve(strict=True)
    except OSError:
        raise ImagesError(f"there is no folder {folder}") from None
    if not root.is_dir():
        raise ImagesError(f"{folder} is not a folder")
    manifest = root / MANIFEST
    if not manifest.is_file():
        raise ImagesError(f"{folder} has no {MANIFEST} with an id and a percorso")
    return CardImages(_checked(root, _listed(manifest)), _font(root))


def _font(root: Path) -> Path | None:
    """Take the one font of a folder. A link may not lead out of the folder."""
    try:
        path = (root / FONT).resolve()
        if not path.is_relative_to(root):
            raise ImagesError(f"{FONT} is outside the folder")
        if not path.is_file():
            return None
        with path.open("rb") as file:
            start = file.read(4)
    except OSError as error:
        raise ImagesError(f"{FONT} cannot be read: {error}") from None
    if start not in _FONT_STARTS:
        raise ImagesError(f"{FONT} is not a TrueType or OpenType font")
    return path


def _listed(manifest: Path) -> list[tuple[str, str]]:
    try:
        with manifest.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise ImagesError(f"{MANIFEST} cannot be read: {error}") from None
    pairs = [(row.get("id"), row.get("percorso")) for row in rows]
    complete = [(name, path) for name, path in pairs if name and path]
    if not rows or len(complete) < len(rows):
        raise ImagesError(f"every row of {MANIFEST} needs an id and a percorso")
    return complete


def _checked(root: Path, pairs: Iterable[tuple[str, str]]) -> dict[str, Path]:
    """Keep the files that exist, and refuse what is not an image of the folder."""
    files: dict[str, Path] = {}
    for name, written in pairs:
        if not IDS.fullmatch(name):
            continue
        if name in files:
            raise ImagesError(f"{name} has two images")
        try:
            path = (root / written).resolve()
            inside = path.is_relative_to(root)
            if not inside:
                raise ImagesError(f"the image of {name} is outside the folder")
            if not path.is_file():
                continue  # the same as a card without an image
            with path.open("rb") as file:
                kind = _kind(file.read(12))
        except (OSError, ValueError) as error:
            raise ImagesError(f"the image of {name} cannot be read: {error}") from None
        if not kind:
            raise ImagesError(f"the image of {name} is not a PNG, JPEG or WebP file")
        files[name] = path
    return files


def _kind(content: bytes) -> str:
    """Tell the type from the content: a name can say anything."""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return ""
