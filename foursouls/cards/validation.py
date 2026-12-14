"""Registry-backed validation for production card ingress.

Registration is independent of implementation completeness. Synthetic fixture
mode permits unregistered/missing IDs, but never a known wrong-category ID.
"""

from __future__ import annotations

from typing import Literal

from foursouls.model.refs import CardId, CardRef

CardCategory = Literal["loot", "treasure", "monster", "character", "bonus_soul"]


class InvalidCardDefinition(ValueError):
    """A physical card cannot be matched to its expected registry."""


def validate_card_id(
    card_id: CardId | None,
    category: CardCategory,
    *,
    location: str,
    allow_synthetic_cards: bool = False,
) -> None:
    # Lazy imports avoid registry-loader dependency cycles. Read the current
    # registries, not cached copies, so validation and lookup cannot diverge.
    from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY
    from foursouls.cards.characters import _REGISTRY as characters
    from foursouls.cards.loot import _LOOT_REGISTRY as loot
    from foursouls.cards.monsters import _REGISTRY as monsters
    from foursouls.cards.treasures import TREASURE_REGISTRY as treasures

    registries = {
        "character": characters,
        "loot": loot,
        "monster": monsters,
        "treasure": treasures,
        "bonus_soul": BONUS_SOUL_REGISTRY,
    }
    if card_id in registries[category]:
        return
    actual = [name for name, registry in registries.items() if card_id in registry]
    if actual:
        reason = "registered as " + ", ".join(actual)
    elif allow_synthetic_cards:
        return
    elif card_id is None or card_id == "":
        reason = "missing card ID"
    else:
        reason = "unknown card ID"
    raise InvalidCardDefinition(
        f"{location}: expected {category}, card_id={card_id!r}: {reason}"
    )


def validate_card_ref(
    ref: CardRef,
    category: CardCategory,
    *,
    location: str,
    allow_synthetic_cards: bool = False,
) -> None:
    validate_card_id(
        ref.card_id,
        category,
        location=f"{location} (instance {ref.instance_id})",
        allow_synthetic_cards=allow_synthetic_cards,
    )


def validate_item_ref(
    ref: CardRef, *, location: str, allow_synthetic_cards: bool = False
) -> None:
    """An item is a treasure or a registered trinket from the loot deck."""
    from foursouls.cards.loot import is_trinket

    if is_trinket(ref.card_id):
        return
    validate_card_ref(
        ref,
        "treasure",
        location=location,
        allow_synthetic_cards=allow_synthetic_cards,
    )
