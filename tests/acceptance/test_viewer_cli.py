"""R17 viewer contract through the public referee and terminal input."""

import json
import re
from dataclasses import FrozenInstanceError, asdict

import pytest

from agents.combat_bot import choose_command
from foursouls.cards.loot import BLANK_RUNE, BOMB_BANG, DIME, LOOT_COIN, TWO_CENTS
from foursouls.cards.monsters import CLOTTY, FLY
from foursouls.cards.names import _STACK_LABELS
from foursouls.cards.treasures import (
    MAMA_MEGA,
    THE_D6,
    TREASURE_REGISTRY,
    YUM_HEART,
    _load_registry,
)
from foursouls.cli.app import run
from foursouls.cli.controller import prompt_action
from foursouls.cli.menus import build_menu
from foursouls.cli.render import render_board, render_events
from foursouls.engine.events import (
    CardDiscarded,
    CardDrawn,
    DebugEvent,
    LootPlayed,
    StackItemCancelled,
)
from foursouls.engine.observation import HiddenDraw
from foursouls.engine.rng import RNG
from foursouls.model.commands import ActivateItem, PassPriority, PlayLoot
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import PlayerTarget, RollTarget, StackItemTarget
from foursouls.rulesets.common.combat import place_monster_card
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import choose_attack, pass_death, place_die, reach_action

A, B = PlayerId("A"), PlayerId("B")


def ref(name, card):
    return CardRef(InstanceId(name), card)


def setup(*, own=(), other=(), items=(), monsters=(), loot=()):
    a, b = PlayerState(A, 5, 5, cents=10), PlayerState(B, 5, 5, cents=10)
    a.hand.extend(own)
    b.hand.extend(other)
    for player, card in items:
        (a if player == A else b).gain_treasure(card)
    return setup_game(
        GameState.from_players([a, b]),
        loot_cards=loot,
        treasure_cards=[],
        monster_cards=monsters,
        rng=RNG(seed=0),
        starting_hand_size=0,
        monster_slot_count=1,
        check_conservation=True,
    )


def cycle(game):
    return tuple(
        event
        for _ in game.state.turn_order
        for event in game.step(PassPriority(), actor=game.acting_seat).events
    )


def leaves(options, prefix=()):
    for index, option in enumerate(options, 1):
        path = (*prefix, str(index))
        if option.action is not None:
            yield path, option.action
        yield from leaves(option.children, path)


def menu_labels(options):
    for option in options:
        yield option.label
        yield from menu_labels(option.children)


def choose_in_terminal(monkeypatch, view, command, *, prefix=(), debug=False):
    menu = build_menu(view, debug=debug)
    offered = list(leaves(menu))
    assert {entry.command for _, entry in offered} == {
        entry.command for entry in view.actions
    }
    assert len(offered) == len(view.actions)
    path, action = next(
        (path, entry) for path, entry in offered if entry.command == command
    )
    answers = iter((*prefix, *path))
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert prompt_action(view, debug=debug) is action
    return action.command


def snapshot(game):
    return (
        game.rng._r.getstate(),
        game.zone_identities.active_bindings(),
        game.stack.items(),
        tuple(game.log.events),
        game.state.turn_number,
    )


def test_opponent_hand_and_deck_order_do_not_change_view_or_policy():
    own = ref("own-coin", LOOT_COIN)
    first, second = ref("deck-secret-one", LOOT_COIN), ref("deck-secret-two", DIME)
    games = [
        setup(
            own=(own,), other=(ref("b-private-rune", BLANK_RUNE),), loot=(first, second)
        ),
        setup(own=(own,), other=(ref("b-private-dime", DIME),), loot=(second, first)),
    ]
    views = []
    for game in games:
        private = game.state.get_player(B).hand[0]
        game.log.append(CardDrawn(B, private, "loot_deck"))
        game.log.append(DebugEvent({"private": private}))
        serial_before = snapshot(game)
        view = game.observe(A)
        views.append(view)
        assert snapshot(game) == serial_before
        assert view.hand[0].ref == own
        assert any(isinstance(event, HiddenDraw) for event in view.events)
        wire = json.dumps(asdict(view), default=str)
        assert "b-private" not in wire and "deck-secret" not in wire
        assert not game.observe(B).actions
        assert any(isinstance(event, CardDrawn) for event in game.observe(B).events)
        with pytest.raises(FrozenInstanceError):
            view.active = B
        game.assert_card_conservation()
    assert views[0] == views[1]
    assert choose_command(views[0]) == choose_command(views[1])
    debug = [
        (
            render_board(view, debug=True),
            render_events(view.events, debug=True),
            tuple(menu_labels(build_menu(view, debug=True))),
        )
        for view in views
    ]
    assert debug[0] == debug[1]
    assert debug[0][2] != tuple(menu_labels(build_menu(views[0])))
    assert "b-private" not in str(debug[0]) and "deck-secret" not in str(debug[0])


def test_grouped_copies_expand_to_exact_command_and_inspection_is_read_only(
    monkeypatch, capsys
):
    first, second = ref("coin-1", LOOT_COIN), ref("coin-2", LOOT_COIN)
    game = setup(own=(first, second), monsters=(ref("fly", FLY),))
    reach_action(game)
    view = game.observe(A)
    before = snapshot(game)
    assert "A Penny! \u00d72" in render_board(view)
    command = choose_in_terminal(
        monkeypatch, view, PlayLoot(second), prefix=("i", "1", "2", "b", "b", "99", "b")
    )
    output = capsys.readouterr().out
    assert "A Penny! (copy 2)" in output and "copy 2" in output
    assert "coin-2" not in output and "Physical copy" not in output
    assert "gain cents" in output
    assert snapshot(game) == before
    debug = choose_in_terminal(
        monkeypatch,
        view,
        PlayLoot(second),
        prefix=("i", "1", "2", "b", "b", "99", "b"),
        debug=True,
    )
    output = capsys.readouterr().out
    assert debug == command
    assert "Physical copy coin-2" in output and "copy 2 [coin-2]" in output
    assert snapshot(game) == before
    direct = setup(own=(first, second), monsters=(ref("fly", FLY),))
    reach_action(direct)
    assert (
        game.step(command, actor=A).events
        == direct.step(PlayLoot(second), actor=A).events
    )
    assert game.state.get_player(A).hand == [first]
    assert cycle(game) == cycle(direct)
    assert game.observe(A) == direct.observe(A)
    assert game.zones.loot_discard.cards == [second]
    game.assert_card_conservation()


def test_item_selection_skips_forced_ability_but_preserves_target_choices(monkeypatch):
    mama, heart = ref("mama", MAMA_MEGA), ref("heart", YUM_HEART)
    game = setup(items=((A, mama), (A, heart)), monsters=(ref("fly", FLY),))
    reach_action(game)
    view = game.observe(A)
    before = snapshot(game)
    category = next(
        option for option in build_menu(view) if option.label == "Activate an item"
    )
    single, targeted = category.children
    assert single.label.startswith("Mama Mega — Tap: Destroy this.")
    assert single.action.command == ActivateItem(mama.instance_id)
    assert not single.children
    assert targeted.label.startswith("Yum Heart — Tap: Choose a player or monster.")
    assert targeted.action is None
    assert {option.action.command for option in targeted.children} == {
        ActivateItem(heart.instance_id, PlayerTarget(A)),
        ActivateItem(heart.instance_id, PlayerTarget(B)),
        ActivateItem(heart.instance_id, game.monster_target(0)),
    }
    command = ActivateItem(heart.instance_id, PlayerTarget(B))
    assert choose_in_terminal(monkeypatch, view, command, prefix=("b",)) == command
    assert snapshot(game) == before


def test_off_turn_paid_response_to_item_over_pending_roll(monkeypatch, tmp_path):
    card = CardId("VIEWER_PAID_CANCEL")
    path = tmp_path / "fixture.yaml"
    path.write_text(
        """
VIEWER_PAID_CANCEL:
  name: Paid cancel fixture
  activations:
    - ability_id: cancel
      costs: [{type: pay_cents, amount: 2}]
      cancellation_scope: item_activation
      effect: {type: cancel_stack_item}
""",
        encoding="utf-8",
    )
    monkeypatch.setitem(TREASURE_REGISTRY, card, _load_registry(path)[card])
    rune, d6, no = ref("rune", BLANK_RUNE), ref("d6", THE_D6), ref("no", card)
    game = setup(own=(rune,), items=((A, d6), (B, no)), monsters=(ref("fly", FLY),))
    reach_action(game)
    game.step(PlayLoot(rune), actor=A)
    cycle(game)
    (die,) = game.pending_rolls()
    labels = [action.target_label for action in game.observe(A).actions]
    assert "A's non-attack roll (4)" in labels
    from foursouls.engine.events import RollModified
    from foursouls.model.rolls import RollOperation

    later = (RollModified(die.stack_id, B, RollOperation.REROLL, 4, 2),)
    assert render_events(later) == "B changed a roll from 4 to 2 (reroll)."
    assert (
        render_events(later, pending=game.observe(A).rolls)
        == "B changed A's non-attack roll from 4 to 2 (reroll)."
    )
    log = list(
        game.step(
            ActivateItem(d6.instance_id, RollTarget(die.stack_id)), actor=A
        ).events
    )
    activation = game.stack.top()
    game.step(PassPriority(), actor=A)
    view = game.observe(B)
    assert [action.target_label for action in view.actions] == ["", "The D6 (A)"]
    board, debug = render_board(view), render_board(view, debug=True)
    rows = board.splitlines()
    assert "  The D6 · A [activated ability] → A's non-attack roll" in rows
    assert "  non-attack roll · A [die roll]" in rows
    assert "  Blank Rune · A [loot play] · resolving" in rows
    assert "  A's non-attack roll: 4" in rows
    assert "#" not in board and "PlayLoot:" not in board and "Roll:" not in board
    assert f"  #{activation.stack_id} The D6 · A" in debug
    assert f"Blank Rune (PlayLoot:{BLANK_RUNE})" in debug
    assert f"[roll #{die.stack_id}]" in debug and f"Roll #{die.stack_id} · " in debug
    assert (view.active, view.priority, view.acting) == (A, B, B)
    assert view.rolls == (die,)
    assert view.stack[-1].source.ref == d6
    assert not game.observe(A).actions
    assert game.pass_if_forced() is None
    command = ActivateItem(
        no.instance_id, StackItemTarget(activation.stack_id), ability_id="cancel"
    )
    assert game.observe(B).players[1].cents == 10
    category = next(
        option for option in build_menu(view) if option.label == "Activate an item"
    )
    (choice,) = category.children
    assert "Pay 2¢: Cancel stack item" in choice.label
    assert choice.action.command == command and not choice.children
    log += game.step(choose_in_terminal(monkeypatch, view, command), actor=B).events
    cancelling = game.observe(A)
    rows = render_board(cancelling).splitlines()
    assert "  Paid cancel fixture · B [activated ability] → The D6" in rows
    assert f"→ The D6 [#{activation.stack_id}]" in render_board(cancelling, debug=True)
    events = cycle(game)
    narrative = render_events((*log, *events))
    assert "  > [The D6] pushed to stack" in narrative
    assert "  > [The D6] was cancelled" in narrative
    assert "#" not in narrative and "Stack entry" not in narrative
    debug_log = render_events((*log, *events), debug=True)
    assert f"  > [#{activation.stack_id} The D6] was cancelled" in debug_log
    assert any(
        isinstance(event, StackItemCancelled) and event.stack_id == activation.stack_id
        for event in events
    )
    assert game.state.get_player(B).cents == 8
    assert game.pending_rolls() == (die,)


@pytest.mark.parametrize("same_label", [False, True])
def test_item_with_two_legal_modes_keeps_both_costs_and_exact_commands(
    monkeypatch, tmp_path, same_label
):
    card = CardId("VIEWER_TWO_MODES")
    path = tmp_path / "fixture.yaml"
    definition = """
VIEWER_TWO_MODES:
  name: Two modes
  activations:
    - ability_id: reroll
      description: Reroll the die.
      costs: [{type: tap_source}]
      target_type: roll
      effect: {type: control_roll, operation: reroll}
    - ability_id: set_face
      description: Set the die to 6.
      costs: [{type: pay_cents, amount: 2}]
      target_type: roll
      effect: {type: control_roll, operation: set, options: [6]}
"""
    if same_label:
        definition = (
            definition.replace("      description: Reroll the die.\n", "")
            .replace("      description: Set the die to 6.\n", "")
            .replace("{type: pay_cents, amount: 2}", "{type: tap_source}")
        )
    path.write_text(definition, encoding="utf-8")
    monkeypatch.setitem(TREASURE_REGISTRY, card, _load_registry(path)[card])
    rune, item = ref("rune", BLANK_RUNE), ref("modes", card)
    game = setup(own=(rune,), items=((A, item),), monsters=(ref("fly", FLY),))
    reach_action(game)
    game.step(PlayLoot(rune), actor=A)
    cycle(game)
    (die,) = game.pending_rolls()
    view = game.observe(A)
    category = next(
        option for option in build_menu(view) if option.label == "Activate an item"
    )
    (source,) = category.children
    assert source.label == "Two modes" and source.action is None
    target = RollTarget(die.stack_id)
    assert {option.action.command for option in source.children} == {
        ActivateItem(item.instance_id, target, ability_id="reroll"),
        ActivateItem(item.instance_id, target, ability_id="set_face"),
    }
    labels = {option.label.split(" → ")[0] for option in source.children}
    if same_label:
        assert labels == {"Tap: Control roll [reroll]", "Tap: Control roll [set_face]"}
    else:
        assert labels == {"Tap: Reroll the die.", "Pay 2¢: Set the die to 6."}
    command = ActivateItem(item.instance_id, target, ability_id="set_face")
    assert choose_in_terminal(monkeypatch, view, command, prefix=("b",)) == command


def test_monster_target_on_stack_shows_position_and_slot_only_in_debug():
    heart = ref("yum", YUM_HEART)
    game = setup(items=((A, heart),), monsters=(ref("fly", FLY),))
    reach_action(game)
    offered = {
        action.command: action.target_label for action in game.observe(A).actions
    }
    assert offered[ActivateItem(heart.instance_id, game.monster_target(0))] == (
        "Fly (position 1)"
    )
    game.step(ActivateItem(heart.instance_id, game.monster_target(0)), actor=A)
    view = game.observe(A)
    board = render_board(view).splitlines()
    assert "  Yum Heart · A [activated ability] → Fly (position 1)" in board
    assert "→ Fly (position 1, slot 0)" in render_board(view, debug=True)


def test_stale_menu_target_keeps_its_original_incarnation(monkeypatch):
    bomb = ref("bomb", BOMB_BANG)
    game = setup(own=(bomb,), monsters=(ref("fly", FLY), ref("clotty", CLOTTY)))
    reach_action(game)
    original = game.monster_target(0)
    view = game.observe(A)
    command = choose_in_terminal(monkeypatch, view, PlayLoot(bomb, original))
    incoming = game.zones.monster_deck.draw(1)[0]
    place_monster_card(game, 0, incoming, cover=True)
    assert game.observe(A).monsters[0].covered[0].ref == original.card_ref
    before = snapshot(game)
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(command, actor=A)
    assert snapshot(game) == before
    game.assert_card_conservation()


@pytest.mark.smoke
def test_terminal_pass_only_boundary_and_private_handoff(monkeypatch, capsys):
    a, b = ref("a-coin", LOOT_COIN), ref("b-rare", DIME)
    game = setup(own=(a,), other=(b,))
    for _ in range(4):
        assert game.pass_if_forced() is not None
    assert game.pass_if_forced() is None
    before = snapshot(game)
    answers = iter(("", "q"))
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    run(game)
    output = capsys.readouterr().out
    assert "You are A" in output and "Your loot: A Penny!" in output
    assert "A Dime!!" not in output and "b-rare" not in output
    assert "\x1b[3J" in output
    assert snapshot(game) == before


def test_reward_preview_and_committed_loot_respect_visibility(monkeypatch):
    from foursouls.cards.monsters import SPIDER
    from foursouls.cli.render import render_events
    from foursouls.model.commands import AttackMonster

    private_reward = ref("private-reward", DIME)
    game = setup(monsters=(ref("spider", SPIDER),), loot=(private_reward,))
    # Put the sole loot in supply after the initial draw, preserving its identity.
    reach_action(game)
    game.state.get_player(A).hand.remove(private_reward)
    game.zones.loot_deck.cards.append(private_reward)
    game.assert_card_conservation()

    assert "Reward preview: 0¢, 1 loot" in render_board(game.observe(B))
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 6)
    choose_attack(game, AttackMonster(0), actor=A)
    place_die(game)
    cycle(game)
    cycle(game)
    pass_death(game)
    mine, other = game.observe(A), game.observe(B)
    assert "gains A Dime!! as a loot reward" in render_events(mine.events)
    assert "gains 1 loot as a reward" in render_events(other.events)
    assert "private-reward" not in json.dumps(asdict(other), default=str)
    game.assert_card_conservation()


def test_public_temporary_modifier_and_charged_item_groups(monkeypatch):
    from foursouls.cards.monsters import CURSED_GAPER

    rune = ref("rune", BLANK_RUNE)
    first, second = ref("d6-first", THE_D6), ref("d6-second", THE_D6)
    game = setup(
        own=(rune,),
        items=((A, first), (A, second)),
        monsters=(ref("gaper", CURSED_GAPER),),
    )
    reach_action(game)
    assert "The D6 \u00d72" in render_board(game.observe(A))
    game.state.get_player(A).items[0].tap()
    split = render_board(game.observe(A))
    assert "The D6 [exhausted, Eternal]" in split
    assert "The D6 [charged, Eternal]" in split
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 4)
    game.step(PlayLoot(rune), actor=A)
    cycle(game)
    cycle(game)
    cycle(game)
    view = game.observe(B)
    (modifier,) = view.monsters[0].modifiers
    assert modifier.attack_delta == 1
    assert modifier.source == view.monsters[0].card.ref
    assert "ATK +1, evasion +0 until turn 1 ends" in render_board(view)


def test_coin_loot_titles_in_menus_inspection_and_event_log():
    penny, cents = ref("penny", LOOT_COIN), ref("cents", TWO_CENTS)
    game = setup(own=(penny, cents))
    reach_action(game)
    view = game.observe(A)
    assert [card.name for card in view.hand] == ["A Penny!", "2 Cents!"]
    assert [card.ref for card in view.hand] == [penny, cents]
    plays = {
        action.command: action.description
        for action in view.actions
        if isinstance(action.command, PlayLoot)
    }
    assert plays == {
        PlayLoot(penny): "Play A Penny! from hand",
        PlayLoot(cents): "Play 2 Cents! from hand",
    }
    board = render_board(view)
    assert "A Penny!" in board and "2 Cents!" in board
    assert "Loot Coin" not in board and "Two Cents" not in board

    played = game.step(PlayLoot(cents), actor=A).events
    stacked = render_board(game.observe(A))
    assert "  2 Cents! · A [loot play]" in stacked and "PlayLoot" not in stacked
    resolved = cycle(game)
    assert [e.card_id for e in played if isinstance(e, LootPlayed)] == [TWO_CENTS]
    assert [e.card_id for e in resolved if isinstance(e, CardDiscarded)] == [TWO_CENTS]
    log = render_events((*played, *resolved))
    assert "A plays 2 Cents!" in log and "A discards 2 Cents!" in log
    assert "  > [2 Cents!] pushed to stack" in log and "  > [2 Cents!] resolves" in log
    assert "PlayLoot" not in log and TWO_CENTS not in log
    narrative = [
        line for line in log.splitlines() if " plays " in line or " discards " in line
    ]
    assert narrative == ["  > A plays 2 Cents!", "  > A discards 2 Cents!"]
    assert game.zones.loot_discard.cards == [cents]
    assert game.state.get_player(A).hand == [penny]
    assert game.state.get_player(A).cents == 12
    game.assert_card_conservation()


def test_item_and_soul_target_labels_use_card_names():
    from foursouls.engine.actions import _target_label
    from foursouls.model.target import ItemTarget, SoulTarget

    first, second, heart = (
        ref("d6-1", THE_D6),
        ref("d6-2", THE_D6),
        ref("yum", YUM_HEART),
    )
    game = setup(items=((A, first), (A, second), (B, heart)))
    assert _target_label(game, ItemTarget(A, second)) == " → The D6 (A, copy 2)"
    assert _target_label(game, ItemTarget(B, heart)) == " → Yum Heart (B)"
    assert _target_label(game, SoulTarget(B, ref("soul", FLY))) == " → Fly (B)"


def test_damage_lines_name_the_monster_and_hide_slot_outside_debug():
    from foursouls.engine.events import DamageDealt

    event = DamageDealt(
        A, None, None, 0, 1, "combat_hit", target_card_ref=ref("fly", FLY)
    )
    assert render_events((event,)) == "  > Fly (position 1) takes 1 damage"
    assert (
        render_events((event,), debug=True)
        == "  > Fly (position 1, slot 0) takes 1 damage"
    )


def test_debug_flag_only_changes_presentation(monkeypatch):
    from foursouls.cli import app

    calls = []
    monkeypatch.setattr(app, "run", lambda **kwargs: calls.append(kwargs))
    app.main([])
    app.main(["--debug"])
    assert calls == [{"debug": False}, {"debug": True}]


def _registered_card_ids():
    from pathlib import Path

    import yaml

    from foursouls.cards.characters import CAIN, EVE, ISAAC, MAGDALENE

    data = Path(__file__).resolve().parents[2] / "foursouls" / "data"
    ids = {str(card) for card in (CAIN, EVE, ISAAC, MAGDALENE)}
    for path in sorted(data.glob("*.yaml")):
        ids.update(yaml.safe_load(path.read_text(encoding="utf-8")))
    return frozenset(ids)


CARD_IDS = _registered_card_ids()
CARD_ID_TOKEN = re.compile(r"(?<![\w!'.])[A-Z0-9][A-Z0-9_!'.]*")
INTERNAL = re.compile(
    r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b"  # snake-case card IDs
    r"|\b(?:loot|monster|treasure|char|eternal|soul|bonus|curse)-\d+\b"
    r"|\(slot \d|\[slot \d|\bslot 0\b"  # 0-based slot indices
    r"|#\d|PlayLoot|Roll:|Ability:|:\d\b|Physical copy|Stack entry"
    # Internal CamelCase stack labels such as CombatHitDamage or Recharge.
    r"|\b(?:" + "|".join(sorted(_STACK_LABELS, key=len, reverse=True)) + r")\b"
)


class _Scanner:
    """Find internal identifiers, including any registered card ID."""

    def findall(self, text):
        cards = [t for t in CARD_ID_TOKEN.findall(text) if t.rstrip(".") in CARD_IDS]
        return INTERNAL.findall(text) + cards

    def search(self, text):
        return bool(self.findall(text))


RAW_IDENTIFIER = _Scanner()


def _inspections(view):
    from foursouls.cli.controller import _inspection_sections
    from foursouls.cli.render import current_card_state, render_inspection

    return (
        render_inspection(card, current_card_state(view, card))
        for _, cards in _inspection_sections(view)
        for card in cards
    )


def test_identifier_scan_rejects_physical_ids_card_ids_and_zero_based_slots():
    leaks = (
        "copy loot-6",
        "Fly (slot 0)",
        "[slot 0]",
        "FLY dies",
        "CAIN",
        "P1 buys DRY_BABY (10c)",
        "P1 buys MEAT! (10c)",
        "  CombatHitDamage · A [combat damage]",
        "  > [MonsterDeath] resolves",
        "[Recharge]",
        "GrantExtraLootPlay",
        "Stack entry 3 was cancelled",
        "  > Damage from A to Fly (position 1, slot 0, copy monster-3)",
    )
    for leak in leaks:
        assert RAW_IDENTIFIER.search(leak), leak
    public = (
        "Fly (position 1)",
        "Place Fly in monster slot 1",
        "Cain",
        "HP 2/3",
        "  combat hit damage · A [combat damage]",
        "P1 buys Meat! (10c)",
        "  > Damage from Horf (position 1) to A: 1 attempted, 0 prevented, 2 dealt",
    )
    for text in public:
        assert not RAW_IDENTIFIER.search(text), text


SCANNED_ROWS = (
    "Combat preview",
    "Waiting for the attack roll",
    "provisional",
    ": final ",
    "  > Damage from ",
    " attempted, ",
    " prevented, ",
)


@pytest.mark.parametrize(
    ("policy", "seed"), [("combat", 0), ("combat", 1), ("economy", 0)]
)
def test_seeded_demo_presentation_shows_no_internal_identifiers(policy, seed):
    from agents import economy_bot
    from foursouls.cli.app import build_demo_game
    from foursouls.engine.events import ShopBought, StackItemPushed

    choose = choose_command if policy == "combat" else economy_bot.choose_command
    game = build_demo_game(seed=seed, check_conservation=False)
    events, labels, bought = list(game.log.events), set(), False
    previews = set()
    for _ in range(4000):  # the diagnostics command cap
        if game.game_over or (policy == "economy" and bought):
            break
        actor = game.acting_seat
        view = game.observe(actor, events=events)
        text = "\n".join(
            (
                render_board(view),
                render_events(view.events, pending=view.rolls),
                *menu_labels(build_menu(view)),
                *_inspections(view),
            )
        )
        assert not RAW_IDENTIFIER.findall(text), RAW_IDENTIFIER.findall(text)
        previews.update(row for row in SCANNED_ROWS if row in text)
        events = list(game.step(choose(view), actor=actor).events)
        labels.update(e.label for e in events if isinstance(e, StackItemPushed))
        bought = bought or any(isinstance(e, ShopBought) for e in view.events)
    # The scan covered internal CamelCase labels such as CombatHitDamage.
    assert labels & set(_STACK_LABELS)
    if policy == "economy":
        assert bought  # purchase lines were rendered and scanned
    else:
        # Monster events and triggered abilities were rendered and scanned.
        assert any(label.startswith("Ability:") for label in labels)
        assert any(label == label.upper() and "_" in label for label in labels)
        # Preview rows before, during and after the die, and damage outcomes
        # with all three values, were rendered and scanned.
        assert previews == set(SCANNED_ROWS)


def test_stack_inspection_lists_a_shared_source_once():
    from foursouls.cli.app import build_demo_game
    from foursouls.cli.controller import _card_choices, _inspection_sections
    from foursouls.cli.menus import copy_numbers

    # Seed 0 under the combat policy: two entries share one source at step 952.
    game = build_demo_game(seed=0, check_conservation=False)
    for _ in range(952):
        game.step(
            choose_command(game.observe(game.acting_seat)), actor=game.acting_seat
        )
    view = game.observe(PlayerId("P2"))
    sources = [entry.source.ref for entry in view.stack if entry.source is not None]
    assert len(sources) > len(set(sources))
    (stack,) = (cards for name, cards in _inspection_sections(view) if name == "Stack")
    assert [card.ref for card in stack] == list(dict.fromkeys(sources))
    choices = _card_choices(stack, False, copy_numbers(view))
    assert len(choices) == len(set(choices))
    assert not any("(copy" in choice for choice in choices)


def test_copy_numbers_agree_across_menu_inspection_and_target_labels():
    from foursouls.cli.controller import _card_choices
    from foursouls.cli.menus import copy_numbers
    from foursouls.engine.actions import _target_label
    from foursouls.model.target import ItemTarget

    hearts = tuple(ref(f"yum-{n}", YUM_HEART) for n in (1, 2, 3))
    game = setup(
        items=tuple((A, heart) for heart in hearts), monsters=(ref("fly", FLY),)
    )
    reach_action(game)
    game.state.get_player(A).items[0].tap()
    view = game.observe(A)
    numbers = copy_numbers(view)
    assert [numbers[h.instance_id] for h in hearts] == [1, 2, 3]

    items = next(o for o in build_menu(view) if o.label == "Activate an item")
    (group,) = items.children
    assert group.label == "Yum Heart \u00d72"
    for option in group.children:
        sources = {action.source_id for _, action in leaves(option.children)}
        (source,) = sources
        assert option.label.startswith(f"copy {numbers[source]} ")
        heart = next(h for h in hearts if h.instance_id == source)
        assert _target_label(game, ItemTarget(A, heart)).endswith(
            f"(A, copy {numbers[source]})"
        )
    assert [o.label.split(" ")[1] for o in group.children] == ["2", "3"]
    (player,) = (p for p in view.players if p.seat == A)
    assert _card_choices(player.items, False, numbers) == (
        "Yum Heart (copy 1)",
        "Yum Heart (copy 2)",
        "Yum Heart (copy 3)",
    )


@pytest.mark.parametrize("debug", [False, True])
def test_run_forwards_debug_presentation_to_the_game_loop(monkeypatch, capsys, debug):
    game = setup(own=(ref("coin", LOOT_COIN),), monsters=(ref("fly", FLY),))
    reach_action(game)
    answers = iter(("", "q"))
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    run(game, debug=debug)
    output = capsys.readouterr().out
    assert ("Pass priority [pass]" in output) is debug
    assert ("Physical copy" in output) is False
    assert "Quit. Goodbye." in output
