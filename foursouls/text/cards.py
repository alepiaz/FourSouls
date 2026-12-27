"""Say in plain sentences what a visible card does in this game.

The rules come from the data that the card shows. A simple effect has one sentence
for each type. An ability with a condition has a written sentence, found by its
``ability_id``, that takes its numbers from the data. A rule without a sentence
stays raw data, so that nobody mistakes a missing text for a missing rule.
"""

from __future__ import annotations

import json
from itertools import groupby

from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY, BonusSoulDef
from foursouls.cards.characters import _REGISTRY as CHARACTERS
from foursouls.cards.loot import _LOOT_REGISTRY
from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.cards.monsters import MonsterDef
from foursouls.cards.treasures import TREASURE_REGISTRY, TreasureDef
from foursouls.engine.observation import CardView
from foursouls.text import catalog, text

_TAP_RULE = '{"window": "tap"'


def card_sentences(card: CardView) -> tuple[str, ...]:
    """Return what the card does, one line for each rule."""
    card_id = card.ref.card_id
    if card_id is None:
        return card.instructions
    if card_id in CHARACTERS:
        return (text("rule.character_tap"),)
    if card_id in BONUS_SOUL_REGISTRY:
        return _bonus_soul(BONUS_SOUL_REGISTRY[card_id])
    if card_id in MONSTERS:
        return (
            *_monster(MONSTERS[card_id]),
            *map(_sentence, filter(is_raw, card.instructions)),
        )
    if card_id in TREASURE_REGISTRY:
        return _treasure(TREASURE_REGISTRY[card_id], card.instructions)
    loot = _LOOT_REGISTRY.get(card_id)
    scope = loot.cancellation_scope if loot else None
    return tuple(_sentence(line, scope=scope) for line in card.instructions if line)


def coin_reward(coins: int, rolled: bool) -> str:
    if not rolled:
        return text("reward.coins", n=coins)
    return text("reward.coins_and_roll", n=coins) if coins else text("reward.roll")


def _bonus_soul(bonus: BonusSoulDef) -> tuple[str, ...]:
    return (
        text(f"bonus.{bonus.metric}", n=bonus.threshold),
        text("bonus.value", n=bonus.soul_value),
    )


def _monster(monster: MonsterDef) -> tuple[str, ...]:
    if monster.is_curse:
        return (text("rule.curse_entry"), text("rule.curse_death"))
    if monster.is_event:
        return ()  # an event has no stats and gives no reward
    return (
        text(
            "monster.base",
            hp=monster.base_hp,
            attack=monster.attack,
            evasion=monster.evade,
        ),
        text(
            "monster.reward",
            coins=coin_reward(monster.reward_coin, monster.reward_coin_roll),
            loot=monster.reward_loot,
            treasure=monster.reward_treasure,
            souls=int(monster.has_soul),
        ),
    )


def _treasure(treasure: TreasureDef, instructions: tuple[str, ...]) -> tuple[str, ...]:
    tap = treasure.tap_effect_description or ""
    if tap and not treasure.activation_options():
        return (text("rule.no_effect"),)
    said = {line: _sentence(line) for line in instructions if line}
    if any(line.startswith(_TAP_RULE) and not is_raw(said[line]) for line in said):
        said.pop(tap, None)  # the sentence of the rule takes its place
    if treasure.recharge_on == "end_of_turn":
        said["recharge"] = text("rule.recharge_end")
    return tuple(said.values())


# ── Rules ───────────────────────────────────────────────────────────────────


def is_raw(line: str) -> bool:
    """Say whether a line is still effect data, because it has no sentence."""
    return line.startswith("{")


def _sentence(line: str, *, scope: str | None = None) -> str:
    """Turn a line of effect data into a sentence, or return it as it is."""
    if not is_raw(line):
        return line
    rule = json.loads(line)
    if "ability_id" in rule:
        return _ability(rule) or line
    window = rule.pop("window", None)
    if scope is not None:
        rule["cancellation_scope"] = str(scope)
    said = _effect(rule)
    if said is None or window not in (None, "tap"):
        return line
    return text("rule.tap", effect=said) if window else said


def _ability(rule: dict) -> str | None:
    key = f"ability.{rule['ability_id']}"
    return text(key, **rule_numbers(rule)) if key in catalog() else None


def rule_numbers(rule: dict) -> dict[str, str]:
    """Collect the numbers of a rule by field name, written as a sentence needs them."""
    return {
        name: _number(name, value)
        for part in (*rule.get("conditions", ()), *rule.get("effects", ()))
        for name, value in part.items()
        if type(value) in (int, list)
    }


def _number(name: str, value: int | list[int]) -> str:
    if isinstance(value, list):
        *others, last = map(str, value)
        return text("rule.or", others=", ".join(others), last=last) if others else last
    return f"{value:+d}" if name.endswith("delta") else str(value)


def _effect(effect: dict) -> str | None:
    """Describe one effect. A field that no sentence mentions leaves it raw."""
    if effect["type"] == "roll_branches":
        return _faces(effect["branches"])
    amounts = [effect[name] for name in ("amount", "count") if name in effect]
    # The key names the type and every other field, so an effect with an
    # unexpected field never gets the sentence of a simpler one.
    key = ".".join(
        [
            "effect",
            effect["type"],
            *(
                value if isinstance(value, str) else name
                for name, value in effect.items()
                if name not in ("type", "amount", "count")
            ),
        ]
    )
    if key not in catalog() or len(amounts) > 1:
        return None
    return text(key, n=amounts[0] if amounts else 0)


def _faces(branches: dict[str, dict]) -> str | None:
    """Give one line to each group of faces in a row that do the same."""
    said = [
        _effect(branches[str(face)]) if str(face) in branches else text("rule.nothing")
        for face in range(1, 7)
    ]
    if None in said:
        return None
    lines = [text("rule.roll")]
    for effect, group in groupby(range(1, 7), key=lambda face: said[face - 1]):
        first, *rest = group
        faces = f"{first}-{rest[-1]}" if rest else str(first)
        lines.append(text("rule.face", faces=faces, effect=effect))
    return "\n".join(lines)
