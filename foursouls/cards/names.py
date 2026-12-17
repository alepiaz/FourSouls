_CARD_NAMES: dict[str, str] = {
    # Loot
    "LOOT_COIN": "A Penny!",
    "TWO_CENTS": "2 Cents!",
    "LOOT_COIN_1": "Loot Coin",
    "LOOT_COIN_2": "2 Loot Coins",
    "LOOT_COIN_3": "3 Loot Coins",
    "BOMB!": "Bomb!",
    "GOLD_BOMB!!": "Gold Bomb!!",
    "SOUL_HEART": "Soul Heart",
    "BLANK_RUNE": "Blank Rune",
    "DIME": "A Dime!!",
    "CAINS_EYE": "Cain's Eye",
    "I_THE_MAGICIAN": "I. The Magician",
    # Event cards
    "CURSED_CHEST": "Cursed Chest",
    "WE_NEED_TO_GO_DEEPER": "We Need To Go Deeper!",
    # Monsters
    "FLY": "Fly",
    "GAPER": "Gaper",
    "SPIDER": "Spider",
    "HORF": "Horf",
    # Characters
    "ISAAC": "Isaac",
    "MAGDALENE": "Magdalene",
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


def stack_label_name(label: str | None, source_name: str | None = None) -> str:
    """Readable name for an internal stack entry label.

    Labels stay unchanged in events and on the stack; only presentation maps
    them. Unknown labels, such as card names, pass through unchanged.
    """
    if not label:
        return source_name or "effect"
    if label in _STACK_LABELS:
        return _STACK_LABELS[label]
    prefix, separator, rest = label.partition(":")
    if separator and prefix == "PlayLoot":
        return pretty_name(rest)
    if separator and prefix == "Roll":
        return f"{rest.replace('_', '-')} roll"
    if separator and prefix == "Ability":
        ability = _words(rest)
        return f"{source_name}: {ability}" if source_name else ability
    if separator and rest.startswith(" "):
        return f"{prefix}: {_words(rest)}"
    return label
