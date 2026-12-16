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
