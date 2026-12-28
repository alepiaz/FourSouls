import re
from collections.abc import Callable

_CARD_NAMES: dict[str, str] = {
    # Loot
    "LOOT_COIN": "A Penny!",
    "TWO_CENTS": "2 Cents!",
    "THREE_CENTS": "3 Cents!",
    "FOUR_CENTS": "4 Cents!",
    "NICKEL": "A Nickel!",
    "LOOT_COIN_1": "Loot Coin",
    "LOOT_COIN_2": "2 Loot Coins",
    "LOOT_COIN_3": "3 Loot Coins",
    "BOMB!": "Bomb!",
    "GOLD_BOMB!!": "Gold Bomb!!",
    "SOUL_HEART": "Soul Heart",
    "BUTTER_BEAN": "Butter Bean!",
    "BLANK_RUNE": "Blank Rune",
    "DIME": "A Dime!!",
    "CAINS_EYE": "Cain's Eye",
    "GOLDEN_HORSESHOE": "Golden Horseshoe",
    "PURPLE_HEART": "Purple Heart",
    "CURVED_HORN": "Curved Horn",
    "BLOODY_PENNY": "Bloody Penny",
    "I_THE_MAGICIAN": "I. The Magician",
    "IV_THE_EMPEROR": "IV. The Emperor",
    "V_THE_HIEROPHANT": "V. The Hierophant",
    "IX_THE_HERMIT": "IX. The Hermit",
    "XVIII_THE_MOON": "XVIII. The Moon",
    # Event cards
    "CHEST_2": "Chest",
    "CURSED_CHEST": "Cursed Chest",
    "WE_NEED_TO_GO_DEEPER": "We Need To Go Deeper!",
    # Monsters
    "FLY": "Fly",
    "GAPER": "Gaper",
    "SPIDER": "Spider",
    "HORF": "Horf",
    # Treasures
    "GREEDS_GULLET": "Greed's Gullet",
    "GUPPYS_HEAD": "Guppy's Head",
    "GUPPYS_PAW": "Guppy's Paw",
    # Characters
    "ISAAC": "Isaac",
    "MAGDALENE": "Maggy",
    "CAIN": "Cain",
    "EVE": "Eve",
}


def pretty_name(card_id_str: str | None) -> str:
    """Convert a raw CardId string to a human-readable display name."""
    if not card_id_str:
        return "?"
    return _CARD_NAMES.get(card_id_str, card_id_str.replace("_", " ").title())


_STACK_LABELS: dict[str, str] = {
    "AbilityDamage": "ability damage",
    "CombatHitDamage": "combat hit damage",
    "CombatMissDamage": "combat miss damage",
    "GrantExtraLootPlay": "extra loot play",
    "LootDamage": "loot damage",
    "MonsterDeath": "monster death",
    "PlayerDeath": "player death",
    "Recharge": "recharge",
}


def _words(identifier: str) -> str:
    return identifier.replace("_", " ").strip()


def _ability_label(ability_id: str, source_name: str | None) -> str:
    # Triggered entries append the effect index, as in "Ability:<id>:0".
    ability = _words(ability_id.split(":", 1)[0])
    return f"{source_name}: {ability}" if source_name else ability


_CARD_ID = re.compile(r"[A-Z0-9][A-Z0-9_!'.]*")


def display_name(text: str) -> str:
    """Return a card's display name for a raw card ID; keep other text."""
    return pretty_name(text) if _CARD_ID.fullmatch(text) else text


_PREFIXED_LABELS: dict[str, Callable[[str, str | None], str]] = {
    "PlayLoot": lambda card_id, _: pretty_name(card_id),
    "Roll": lambda category, _: f"{category.replace('_', '-')} roll",
    "Ability": _ability_label,
}


def stack_label_name(label: str | None, source_name: str | None = None) -> str:
    """Readable name for an internal stack entry label.

    Labels stay unchanged in events and on the stack; only presentation maps
    them. Monster events are labelled with their card ID, optionally followed
    by ": <ability_id>"; other labels, such as item names, pass through.
    """
    if not label:
        return source_name or "effect"
    if label in _STACK_LABELS:
        return _STACK_LABELS[label]
    prefix, separator, rest = label.partition(":")
    handler = _PREFIXED_LABELS.get(prefix) if separator else None
    if handler is not None:
        return handler(rest, source_name)
    if separator and rest.startswith(" "):
        return f"{display_name(prefix)}: {_words(rest)}"
    return display_name(label)
