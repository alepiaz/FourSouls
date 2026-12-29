"""R27.3-5: the texts of the clients, their keys and the sentences of the cards."""

import ast
import json
import re
from dataclasses import fields, replace
from pathlib import Path

import pytest

import foursouls
from agents.scoring_bot import scoring_policy
from foursouls import text as texts
from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY
from foursouls.cards.loot import _LOOT_REGISTRY, DIME, LOOT_COIN
from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.cards.monsters import FLY
from foursouls.cards.names import _STACK_LABELS, pretty_name
from foursouls.cards.treasures import DRY_BABY, TREASURE_REGISTRY
from foursouls.cli.render import render_event, render_inspection
from foursouls.engine import events as ev
from foursouls.engine.continuation import StopReason
from foursouls.engine.observation import (
    _PUBLIC_EVENTS,
    HiddenDraw,
    HiddenLootTransfer,
    HiddenPileLook,
    _card,
)
from foursouls.engine.rng import RNG
from foursouls.gui import web
from foursouls.gui.scene import Scene, draw
from foursouls.model.abilities import PayCentsCost, TapSourceCost
from foursouls.model.decisions import DecisionOutcome, DecisionResult
from foursouls.model.phase import NextStep, Phase
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.rolls import RollCategory, RollOperation
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import ItemTarget, MonsterTarget, PlayerTarget
from foursouls.profiles import (
    MIXED_EDITION_DEMO_3C,
    PLAYABLE,
    PROFILES,
    build_game,
)
from foursouls.text import catalog, text, word
from foursouls.text.cards import (
    activation_rule,
    card_sentences,
    is_raw,
    rule_numbers,
)

PACKAGE = Path(foursouls.__file__).parent
REVIEWED = Path(__file__).parent / "fixtures" / "ability_sentences.json"
A, B = PlayerId("Ann"), PlayerId("Bob")
FLY_CARD, COIN, BABY = (
    CardRef(InstanceId(card.lower()), card) for card in (FLY, LOOT_COIN, DRY_BABY)
)


def profile_cards():
    """List every card of a named profile, with the characters and their items."""
    return sorted(set().union(*(profile.designs() for profile in PROFILES.values())))


def shown(card_id):
    return _card(CardRef(InstanceId("card"), card_id))


def abilities():
    """Find the rules with an ability ID on the cards of the profiles."""
    lines = (line for card in profile_cards() for line in shown(card).instructions)
    rules = [json.loads(line) for line in lines if is_raw(line)]
    for card in profile_cards():
        if card in TREASURE_REGISTRY:
            rules += map(activation_rule, TREASURE_REGISTRY[card].activations)
    named = [rule for rule in rules if "ability_id" in rule]
    found = {rule["ability_id"]: rule for rule in named}
    assert len(found) == len(named)  # two cards never share a sentence by accident
    return found


# ── Cards ───────────────────────────────────────────────────────────────────


def test_no_card_of_a_profile_shows_raw_data():
    cards = profile_cards()
    # The demo alone has 43, with the characters and their items.
    assert len(MIXED_EDITION_DEMO_3C.designs()) == 43 < len(cards)
    raw = {
        card: line
        for card in cards
        for line in card_sentences(shown(card))
        if re.search(r"[{}_→]|Stub", line)
    }
    assert raw == {}
    for card in cards:
        printed = render_inspection(shown(card))
        assert "{" not in printed and "type " not in printed


def test_a_card_without_a_sentence_keeps_its_data():
    # An unexpected field must never get the sentence of a simpler effect.
    card = shown(DIME)
    for data in (
        '{"type": "gain_cents", "amount": 10, "only_if": "dead"}',
        '{"type": "unheard_of", "amount": 1}',
        '{"ability_id": "unheard_of", "kind": "static"}',
        '{"window": "roll", "type": "gain_cents", "amount": 10}',
        '{"type": "set_roll", "options": [1, 6], "only_if": "dead"}',
        '{"type": "control_roll", "operation": "add", "options": [0, 2]}',
        '{"type": "control_roll", "operation": "add", "options": [1], "category": "x"}',
        '{"type": "unheard_of", "options": [1]}',
    ):
        odd = type(card)(card.ref, card.name, instructions=(data,))
        assert card_sentences(odd) == (data,)


def test_an_ability_with_another_cost_is_not_told_as_a_tap(monkeypatch):
    sack = TREASURE_REGISTRY[CardId("SACK_HEAD")]
    assert card_sentences(shown(CardId("SACK_HEAD")))[0].startswith("Tap: ")
    paid = replace(sack.activations[0], costs=(TapSourceCost(), PayCentsCost(amount=1)))
    changed = replace(sack, activations=(paid, *sack.activations[1:]))
    monkeypatch.setitem(TREASURE_REGISTRY, CardId("SACK_HEAD"), changed)
    card = shown(CardId("SACK_HEAD"))
    assert card_sentences(card)[0] == next(filter(None, card.instructions))


@pytest.mark.parametrize(
    ("card", "first", "last"),
    [
        ("BOOK_OF_BELIAL", "Tap: Add 1 to a dice roll, or subtract 1 from it.", None),
        ("SPOON_BENDER", "Tap: Add 1 to a dice roll.", None),
        ("LUCKY_FOOT", "Tap: Add up to 2 to a non-attack roll.", None),
        ("MINI_MUSH", "Tap: Subtract up to 2 from a dice roll.", None),
        ("GODHEAD", "Tap: Change the result of a dice roll to 1 or 6.", None),
        ("DICE_SHARD", "Choose a dice roll. Its controller rerolls it.", None),
        ("NO!", "Tap: Cancel an activated ability of an item.", None),
        ("DARK_CHEST", "Roll a die:", "5-6: The active player takes 2 damage."),
        ("CHEST", "Roll a die:", "5-6: The active player gains 6¢."),
        ("CHEST_2", "Roll a die:", "5-6: The active player draws 3 loot cards."),
        (
            "CURVED_HORN",
            "Trinket: when you play this, it becomes an item that you control.",
            "You have +1 attack for your first attack roll each turn.",
        ),
    ],
)
def test_a_card_of_the_trial_deck_reads_as_a_sentence(card, first, last):
    lines = "\n".join(card_sentences(shown(CardId(card)))).split("\n")
    assert lines[0] == first
    assert last is None or lines[-1] == last


def test_every_registered_card_can_be_read_without_an_error():
    for registry in (_LOOT_REGISTRY, MONSTERS, TREASURE_REGISTRY, BONUS_SOUL_REGISTRY):
        for card in registry:
            assert render_inspection(shown(card)).startswith(shown(card).name)


def test_a_changed_rule_needs_a_new_look_at_its_sentence():
    """Compare each rule with the one that was read when its sentence was written.

    The numbers that a sentence takes from the data can change freely. For any
    other change, read the sentence again, then update the reviewed file.
    """

    def outline(rule, sentence):
        used = set(re.findall(r"\{(\w+)\}", sentence))
        assert used <= set(rule_numbers(rule))
        kept = {**rule}
        for part in ("conditions", "effects"):
            kept[part] = [
                {
                    name: f"{{{name}}}" if name in used else value
                    for name, value in p.items()
                }
                for p in rule.get(part, ())
            ]
        return {"sentence": sentence, "rule": kept}

    now = {
        name: outline(rule, catalog()[f"ability.{name}"])
        for name, rule in sorted(abilities().items())
    }
    assert now == json.loads(REVIEWED.read_text(encoding="utf-8"))
    for rule in abilities().values():
        names = [
            name
            for part in (*rule.get("conditions", ()), *rule["effects"])
            for name, value in part.items()
            if type(value) in (int, list)
        ]
        assert len(names) == len(set(names))  # no number hides another


# ── Keys ────────────────────────────────────────────────────────────────────

FAMILIES = {
    "phase": [phase.value for phase in Phase],
    "roll": [category.value for category in RollCategory],
    "roll.owned": [category.value for category in RollCategory],
    "operation": [operation.value for operation in RollOperation],
    "stack_kind": [kind.value for kind in StackKind],
    "stack": list(_STACK_LABELS),
    "deck": ["loot", "monster", "treasure"],
    "deck_name": ["loot", "monster", "treasure"],
    "pile": ["deck", "discard"],
    "profile": PLAYABLE,
    "bonus": [bonus.metric for bonus in BONUS_SOUL_REGISTRY.values()],
    "fizzle": [
        *(reason.value for reason in StopReason),
        "validate_failed",
        "child_failed",
        "combat_ended",
    ],
    "shield": [
        "capped_shield",
        "damage_cap",
        "modify",
        "prevent",
        "prevent_on_roll",
        "shield",
        "whole_damage_shield",
    ],
    "protection": [
        "capped_shield",
        "damage_cap",
        "modify",
        "prevent",
        "prevent_on_roll",
        "shield",
        "whole_damage_shield",
    ],
    "decline": [
        "look_and_bottom",
        "payment",
        "reorder",
        "return_non_event_monsters",
        "search",
        "swap",
    ],
    "order": [
        "capped_shield",
        "modify",
        "prevent",
        "prevent_on_roll",
        "shield",
        "whole_damage_shield",
    ],
    "next": [step.value for step in NextStep if step.name not in ("STACK", "NOTHING")],
    "preview": [
        f"{status}_{result}"
        for status in ("final", "provisional")
        for result in ("hit", "miss")
    ],
}
# The data of the profile cards decides which of these are read.
FROM_CARDS = re.compile(r"(ability|effect)\.")


def named_abilities():
    """Only a triggered ability waits on the stack, so only it needs a name there."""
    return {
        f"ability_name.{name}"
        for name, rule in abilities().items()
        if rule["kind"] == "triggered"
    } | {"ability_name.curse_discard"}  # the rule of every curse, not of a card


def keys_in_code():
    """Collect the keys written in the clients, and those built from a family."""
    heads = {key.split(".")[0] for key in catalog()}
    sources = [
        *(PACKAGE / "text").glob("*.py"),
        *(PACKAGE / "gui").glob("*.py"),
        PACKAGE / "cli" / "render.py",
    ]
    literals = {
        node.value
        for source in sources
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    page = "".join(
        (web.PAGE / name).read_text(encoding="utf-8")
        for name in ("index.html", "scene.js")
    )
    found = {
        word
        for word in literals
        if re.fullmatch(r"[a-z_]+\.[a-z_.]+", word)
        and word.split(".")[0] in heads
        and not word.endswith((".css", ".js", "."))
    }
    return (
        found
        | set(re.findall(r"\bpage\.\w+", page))
        | {
            f"{family}.{value}"
            for family, values in FAMILIES.items()
            for value in values
        }
    )


def test_no_key_is_missing_or_unused(monkeypatch):
    read = set()

    class Recorder(dict):
        def __getitem__(self, key):
            read.add(key)
            return super().__getitem__(key)

    everything = Recorder(catalog())
    monkeypatch.setattr(texts, "catalog", lambda: everything)
    for card in profile_cards():
        card_sentences(shown(card))
    from_cards = {key for key in read if FROM_CARDS.match(key)}
    wanted = keys_in_code() | from_cards | named_abilities()
    assert wanted - set(everything) == set(), "missing"
    assert set(everything) - wanted == set(), "unused"


def asked(node):
    """Return the keys and the value names of one use of a text in the code."""
    if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("text", "_line"):
        if any(value.arg is None for value in node.keywords):
            return (), set()  # the table of plain events passes its values on
        key, names = node.args[0], {value.arg for value in node.keywords}
    elif isinstance(node, ast.Tuple) and any(
        isinstance(value, ast.Lambda) for value in node.elts
    ):
        key, values = node.elts
        names = {name.value for name in values.body.keys}
    else:
        return (), set()
    keys = (key.body, key.orelse) if isinstance(key, ast.IfExp) else (key,)
    return [key.value for key in keys if isinstance(key, ast.Constant)], names


def test_every_value_in_a_text_is_given_by_its_caller():
    """A wrong {name} would show "undefined" in the page, or stop a game."""

    def missing(key, names):
        said = catalog()[key]
        forms = said.values() if isinstance(said, dict) else [said]
        return set(re.findall(r"\{(\w+)\}", " ".join(forms))) - names

    checked = set()
    for source in (*(PACKAGE / "gui").glob("*.py"), PACKAGE / "cli" / "render.py"):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            keys, names = asked(node)
            for key in keys:
                assert missing(key, names) == set(), key
                checked.add(key)
    assert {"scene.tie", "scene.top", "event.combat", "event.discards"} <= checked

    script = (web.PAGE / "scene.js").read_text(encoding="utf-8")
    scene = {field.name for field in fields(Scene)}
    given = {
        key: scene if values == "scene" else set(re.findall(r"(\w+):", values))
        for key, values in re.findall(
            r'say\("(page\.\w+)", (scene|\{[^}]*\})\)', script
        )
    }
    assert {"page.you", "page.status", "page.hint_question"} <= set(given)
    for key in catalog():
        if key.startswith("page."):
            assert missing(key, given.get(key, set())) == set(), key


def test_the_catalog_is_sorted_out_for_other_languages():
    path = PACKAGE / "text" / "en.json"
    pairs = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=list)
    assert len({key for key, _ in pairs}) == len(pairs)  # no key is written twice
    for key, value in catalog().items():
        forms = [value]
        if isinstance(value, dict):
            assert set(value) == {"one", "other"} and "{n}" in value["other"], key
            forms = list(value.values())
        assert all(form.strip() == form and form for form in forms), key
        # Python and the page fill the same plain {name}, without format codes.
        assert all(re.sub(r"\{\w+\}", "", form).count("{") == 0 for form in forms), key


def test_text_picks_the_plural_and_refuses_an_unknown_key():
    assert text("effect.all_draw_loot", n=1) == "Each player draws 1 loot card."
    assert text("effect.all_draw_loot", n=2) == "Each player draws 2 loot cards."
    with pytest.raises(KeyError):
        text("page.unheard_of")
    # A new value of the engine must not stop a game.
    assert word("fizzle", "combat_ended") == "combat ended"
    assert word("fizzle", "never_seen_before") == "never seen before"


# ── Events ──────────────────────────────────────────────────────────────────

EVENTS = [
    (ev.GameSetupCompleted((A, B), 3, 2, 2), "The game begins"),
    (ev.ActivePlayerChanged(A, B), "Bob is now the active player"),
    (ev.DestructionCommitted(BABY), "Dry Baby is destroyed"),
    (ev.ItemGiven(BABY, A, B, "entry"), "Ann gives Dry Baby to Bob"),
    (
        ev.PreventionGranted(PlayerTarget(A), 1),
        "Ann is protected from the next 1 damage this turn",
    ),
    (
        ev.PreventionGranted(
            MonsterTarget(0, FLY_CARD, "entry"), 1, entire_instance=True
        ),
        "Fly (position 1) is protected from the next instance of damage this turn",
    ),
    (
        ev.CappedPreventionGranted(PlayerTarget(A), 2),
        "Ann is protected from up to 2 of the next instance of damage this turn",
    ),
    (ev.HpPaid(A, 1), "Ann pays 1 HP"),
    (ev.LootTransferred(A, B, COIN, False), "Ann gives A Penny! to Bob"),
    (HiddenLootTransfer(A, B, True), "Bob steals a loot card from Ann"),
    (ev.MonsterEnteredActiveSlot(1, FLY_CARD), "Fly (position 2) enters play"),
    (
        ev.EventEntered(0, CardRef(InstanceId("e"), CardId("CURSED_CHEST")), "x"),
        "The event Cursed Chest enters play",
    ),
    (ev.MonsterRewardsGained(A, 0, FLY_CARD), "Ann gets the rewards of Fly"),
    (
        ev.DeathPenaltyPaid(A, BABY, COIN, 1, 2),
        "Ann pays the death penalty: Dry Baby destroyed, A Penny! discarded, "
        "1¢, 2 cards exhausted",
    ),
    (
        ev.DeathPenaltyPaid(A, None, None, 0, 1),
        "Ann pays the death penalty: 1 card exhausted",
    ),
    (
        ev.DeathPenaltyPaid(A, None, None, 0, 0),
        "Ann has nothing to pay for the death penalty",
    ),
    (
        ev.DecisionCompleted(DecisionResult(1, A, DecisionOutcome.DECLINED)),
        "Ann answers a choice",
    ),
    (ev.RewardDrawShortfall(A, FLY_CARD, "loot", 2, 1), "Ann drew 1 of 2 from loot"),
    (ev.PileObserved("loot", "deck", (COIN,), A), "Looked at loot deck: A Penny!"),
    (
        ev.PileObserved("monster", "discard", (), None),
        "Revealed monster discard: empty",
    ),
    (ev.HandObserved(B, (COIN,), A), "Looked at Bob's hand: A Penny!"),
    (
        ev.ItemVoteCast(1, A, ItemTarget(B, BABY), 2),
        "Ann votes for Dry Baby (Bob, copy 2)",
    ),
    (ev.PlayerDied(A, 0, "FLY"), "Ann is killed by Fly!"),
    (ev.PlayerDied(A, None, "unknown"), "Ann dies!"),
    (HiddenDraw(B, False), "Bob draws a card"),
    (HiddenPileLook(B, "loot", "deck", 5), "Bob looks at 5 cards of the loot deck"),
    (
        HiddenPileLook(B, "monster", "discard", 1),
        "Bob looks at 1 card of the monster discard",
    ),
    (HiddenDraw(B, True), "Bob gains 1 loot as a reward"),
    (ev.CoinsLost(A, 2, "x"), "Ann loses 2c"),
    (ev.CoinsSpent(A, 2, "x"), "Ann spends 2c"),
    (
        ev.EffectFizzled(1, "combat_ended", "Recharge"),
        "[recharge] fizzles (combat ended)",
    ),
    (
        ev.StackItemPushed(1, A, "Ability:bony_attack_bonus:0"),
        "[Bony: attack bonus] pushed to stack",
    ),
    (
        ev.StackItemPushed(1, A, "WE_NEED_TO_GO_DEEPER: return_monsters"),
        "[We Need To Go Deeper!: return monsters] pushed to stack",
    ),
    (ev.StackItemCancelled(1, "Roll:attack"), "[attack roll] was cancelled"),
]


@pytest.mark.parametrize(("event", "line"), EVENTS, ids=lambda value: str(value)[:40])
def test_an_event_is_told_in_words(event, line):
    assert render_event(event) == f"  > {line}"


def test_no_public_event_shows_its_internal_name():
    """An event without a sentence falls back to its class name."""
    source = (PACKAGE / "cli" / "render.py").read_text(encoding="utf-8")
    told = set()
    for node in ast.walk(ast.parse(source)):
        # A type in a signature tells nothing. A table or an isinstance test does.
        places = node.keys if isinstance(node, ast.Dict) else ()
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "isinstance":
            places = list(ast.walk(node.args[1]))
        told |= {place.attr for place in places if isinstance(place, ast.Attribute)}
        told |= {place.id for place in places if isinstance(place, ast.Name)}
    private = (
        ev.CardDrawn,
        ev.DecisionCompleted,
        ev.HandObserved,
        ev.LootTransferred,
        ev.PileObserved,
    )
    assert {kind.__name__ for kind in (*_PUBLIC_EVENTS, *private)} <= told


# ── The page ────────────────────────────────────────────────────────────────


def test_every_text_of_the_scene_comes_from_a_key(monkeypatch):
    """Hide the letters of every text. What is left must be a name of the game."""

    def hide(value):
        if isinstance(value, dict):
            return {form: hide(part) for form, part in value.items()}
        return "".join(
            part if part.startswith("{") else re.sub(r"[^\W\d_]", "~", part)
            for part in re.split(r"(\{\w+\})", value)
        )

    hidden = {key: hide(value) for key, value in catalog().items()}
    monkeypatch.setattr(texts, "catalog", lambda: hidden)
    registries = (_LOOT_REGISTRY, MONSTERS, TREASURE_REGISTRY)
    names = {A, B, *map(pretty_name, profile_cards())}
    names |= {pretty_name(card) for registry in registries for card in registry}
    known = {part for name in names for part in re.findall(r"[^\W\d_]+", name)}

    game = build_game(MIXED_EDITION_DEMO_3C, (A, B), seed=3)
    policies = {seat: scoring_policy(RNG(1)) for seat in (A, B)}
    events, left, drawn = game.log.events, set(), 0
    while not game.game_over and drawn < 700:
        seat = game.acting_seat
        view = game.observe(seat, events=events)
        scene = draw(view, 1).as_dict()
        # The engine writes the offered actions and the question of a decision.
        del scene["offers"], scene["question"]
        left |= {
            word for said in strings(scene) for word in re.findall(r"[^\W\d_]+", said)
        }
        events = game.step(policies[seat](view), actor=seat).events
        drawn += 1
    assert drawn == 700
    assert left <= known, left - known


def strings(value):
    if isinstance(value, dict):
        for name, part in value.items():
            if name not in ("place", "kind", "look", "image"):
                yield from strings(part)
    elif isinstance(value, (list, tuple)):
        for part in value:
            yield from strings(part)
    elif isinstance(value, str):
        yield value


def test_the_page_holds_its_texts_only_by_key(monkeypatch):
    html = (web.PAGE / "index.html").read_text(encoding="utf-8")
    between = re.sub(r"<[^>]*>|\{\{[\w.]+\}\}", " ", html)
    assert not between.split()
    labels = re.findall(r'(?:aria-label|title|alt|placeholder)="([^"]*)"', html)
    assert labels and all(re.fullmatch(r"\{\{page\.\w+\}\}", label) for label in labels)

    script = (web.PAGE / "scene.js").read_text(encoding="utf-8")
    code = re.sub(r"^\s*//.*$|\s// .*$", "", script, flags=re.MULTILINE)
    quoted = re.findall(r'"([^"\n]*)"|`([^`]*)`', code)
    spoken = [
        one or re.sub(r"\$\{[^}]*\}", "", two)
        for one, two in quoted
        if re.search(
            r"[A-Za-z]{2,} [A-Za-z]{2,}", one or re.sub(r"\$\{[^}]*\}", "", two)
        )
    ]
    assert spoken == ["use strict"]

    odd = {**catalog(), "page.choice_title": 'A <b> & "c"</script>'}
    monkeypatch.setattr(texts, "catalog", lambda: odd)
    monkeypatch.setattr(web, "catalog", lambda: odd)
    served = web.index_page()
    assert "{{" not in served
    assert "A &lt;b&gt; &amp; &quot;c&quot;&lt;/script&gt;" in served
    data = served.split('type="application/json">')[1].split("</script>")[0]
    words = json.loads(data)
    assert words == {key: odd[key] for key in odd if key.startswith("page.")}
