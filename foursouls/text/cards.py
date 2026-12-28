"""Say in plain sentences what a visible card does in this game.

The rules come from the data that the card shows. A simple effect has one sentence
for each type. An ability with a condition, or with instructions of its own, has a
written sentence, found by its ``ability_id``, that takes its numbers from the data.
A rule without a sentence
stays raw data, so that nobody mistakes a missing text for a missing rule.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from itertools import groupby

from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY, BonusSoulDef
from foursouls.cards.characters import _REGISTRY as CHARACTERS
from foursouls.cards.loot import _LOOT_REGISTRY, LootDef
from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.cards.monsters import MonsterDef
from foursouls.cards.treasures import TREASURE_REGISTRY, ItemActivation, TreasureDef
from foursouls.engine.observation import CardView
from foursouls.model.refs import CardId
from foursouls.text import catalog, text

_TAP_RULE = '{"window": "tap"'
_TAP = {"type": "tap_source"}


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
            *(
                _sentence(line, event=True)
                for line in card.instructions
                if is_raw(line)
            ),
        )
    if card_id in TREASURE_REGISTRY:
        return _treasure(TREASURE_REGISTRY[card_id], card.instructions)
    return _loot(_LOOT_REGISTRY.get(card_id), card.instructions)


def ability_sentence(ability_id: str) -> str:
    """Return the sentence of an ability that triggers, or an empty text."""
    cards = (*MONSTERS.values(), *_LOOT_REGISTRY.values(), *TREASURE_REGISTRY.values())
    for card in cards:
        for ability in card.abilities:
            if ability.ability_id == ability_id:
                rule = ability.model_dump_json(exclude_none=True, exclude_unset=True)
                return _ability(json.loads(rule)) or ""
    return ""


def activation_sentence(card_id: CardId | None) -> str:
    """Return the sentence of an item that was used and left no event.

    The game does not say which ability was used. Of two, only an exchange of
    hands leaves no event.
    """
    item = TREASURE_REGISTRY.get(card_id) if card_id else None
    rules = [activation_rule(used) for used in item.activations] if item else []
    if len(rules) > 1:
        rules = [rule for rule in rules if _exchanges_hands(rule)]
    return (_ability(rules[0]) or "") if rules else ""


def _exchanges_hands(rule: dict) -> bool:
    operations = {effect.get("operation") for effect in rule["effects"]}
    return bool(operations & {"look_and_swap", "rotate_left"})


def survival_sentence(card_id: CardId | None) -> str:
    """Return the sentence of the ability that keeps a monster from dying."""
    monster = MONSTERS.get(card_id) if card_id else None
    for ability in monster.abilities if monster else ():
        if getattr(ability.trigger, "event_type", "") == "MonsterDeathWouldOccur":
            return ability_sentence(ability.ability_id)
    return ""


def rolled_sentence(card_id: CardId | None, face: int) -> str:
    """Say what a die rolled for a card does, or return an empty text.

    It covers a card that has something for each face, a reward in cents and a
    monster that a face protects.
    """
    if card_id is None:
        return ""
    if card_id in _LOOT_REGISTRY:
        return _face_effect(_LOOT_REGISTRY[card_id], face, event=False)
    if card_id not in MONSTERS:
        return ""
    monster = MONSTERS[card_id]
    if (safe := _protecting_face(monster)) is not None:
        return text("rule.die_protects" if face == safe else "rule.die_fails")
    if monster.reward_coin_roll:
        return text("rule.die_reward", n=face)
    return _face_effect(monster, face, event=True)


def _face_effect(card: LootDef | MonsterDef, face: int, *, event: bool) -> str:
    branches = json.loads(card.inspection_effect or "{}").get("branches")
    if not branches:
        return ""
    if str(face) not in branches:
        return text("rule.nothing")
    return _effect(branches[str(face)], event=event) or ""


def _protecting_face(monster: MonsterDef) -> int | None:
    """Return the face that prevents damage to a monster, if a die decides it."""
    return next(
        (
            effect.face
            for ability in monster.abilities
            for effect in ability.effects
            if effect.type == "prevent_damage_on_roll"
        ),
        None,
    )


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


def _loot(loot: LootDef | None, instructions: tuple[str, ...]) -> tuple[str, ...]:
    scope = loot.cancellation_scope if loot else None
    said = tuple(_sentence(line, scope=scope) for line in instructions if line)
    return (text("rule.trinket"), *said) if loot and loot.is_trinket else said


def _treasure(treasure: TreasureDef, instructions: tuple[str, ...]) -> tuple[str, ...]:
    tap = treasure.tap_effect_description or ""
    said = {line: _sentence(line) for line in filter(None, instructions)}
    for activation in treasure.activations:
        _say_tap(activation, said)
    if any(line.startswith(_TAP_RULE) and not is_raw(said[line]) for line in said):
        said.pop(tap, None)  # the sentence of the rule takes its place
    if treasure.recharge_on == "end_of_turn":
        said["recharge"] = text("rule.recharge_end")
    return tuple(said.values())


def _say_tap(activation: ItemActivation, said: dict[str, str]) -> None:
    """Put a sentence on the line of an ability that costs only its own tap."""
    rule = activation_rule(activation)
    sentence = _ability(rule)
    if sentence is None or rule["costs"] != [_TAP]:
        return
    data = f"{activation.ability_id} ("
    line = next(line for line in said if line.startswith(data))
    said[line] = text("rule.tap", effect=sentence)


# ── Rules ───────────────────────────────────────────────────────────────────


def is_raw(line: str) -> bool:
    """Say whether a line is still effect data, because it has no sentence."""
    return line.startswith("{")


def activation_rule(activation: ItemActivation) -> dict:
    """Write an activated ability in the form of the other rules with an ID."""
    effect = json.loads(activation.inspection_effect)
    rule = {
        "ability_id": activation.ability_id,
        "kind": str(activation.mode),
        "costs": [json.loads(cost.model_dump_json()) for cost in activation.costs],
        "effects": effect.pop("instructions", None) or [effect],
    }
    for name in ("target_type", "cancellation_scope"):
        if (value := getattr(activation, name)) is not None:
            rule[name] = str(value)
    return rule


def _sentence(line: str, *, scope: str | None = None, event: bool = False) -> str:
    """Turn a line of effect data into a sentence, or return it as it is.

    What an ``event`` gives goes to the active player, who may not be the reader.
    """
    if not is_raw(line):
        return line
    rule = json.loads(line)
    if "ability_id" in rule:
        return _ability(rule) or line
    window = rule.pop("window", None)
    if scope is not None:
        rule["cancellation_scope"] = str(scope)
    said = _effect(rule, event=event)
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


def _effect(effect: dict, *, event: bool = False) -> str | None:
    """Describe one effect. A field that no sentence mentions leaves it raw."""
    if effect["type"] == "roll_branches":
        return _faces(effect["branches"], event=event)
    if "options" in effect:
        return _changed_roll(effect)
    amounts = [effect[name] for name in ("amount", "count") if name in effect]
    key = _effect_key(effect, event=event)
    if key not in catalog() or len(amounts) > 1:
        return None
    # Without a count, a card draws one.
    return text(key, n=amounts[0] if amounts else 1)


def _effect_key(effect: dict, *, event: bool) -> str:
    """Name the type and every other field.

    So an effect with an unexpected field never gets the sentence of a simpler one.
    """
    kind = effect["type"]
    if event and f"effect.event.{kind}" in catalog():
        kind = f"event.{kind}"
    fields = (
        value if isinstance(value, str) else name
        for name, value in effect.items()
        if name not in ("type", "amount", "count")
    )
    return ".".join(["effect", kind, *fields])


def _changed_roll(effect: dict) -> str | None:
    """Describe a change to a roll that is chosen among some numbers."""
    rest = {**effect}
    options, kind = rest.pop("options"), rest.pop("type")
    operation = rest.pop("operation", "set" if kind == "set_roll" else None)
    category = rest.pop("category", "any")
    if kind not in ("control_roll", "set_roll") or rest:
        return None
    if operation == "add":
        operation = _addition(options)
    key = f"effect.roll.{operation}.{category}"
    if key not in catalog():
        return None
    return text(key, n=max(map(abs, options)), options=_number("options", options))


def _addition(options: Sequence[int]) -> str | None:
    """Name the shape of the numbers that can be added to a roll."""
    top = max(map(abs, options))
    shapes = {
        "add": [top],
        "add_or_subtract": [top, -top],
        "add_up_to": list(range(top + 1)),
        "subtract_up_to": [-n for n in range(top + 1)],
    }
    return next((name for name, shape in shapes.items() if shape == options), None)


def _faces(branches: dict[str, dict], *, event: bool) -> str | None:
    """Give one line to each group of faces in a row that do the same."""
    said = [
        _effect(branches[str(face)], event=event)
        if str(face) in branches
        else text("rule.nothing")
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
