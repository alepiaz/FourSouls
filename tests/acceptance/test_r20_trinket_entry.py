"""R20.2: a resolved Trinket keeps its loot identity and deck origin."""

from dataclasses import replace
from pathlib import Path

import pytest

from foursouls.cards import loot
from foursouls.cards.loot import BUTTER_BEAN, LOOT_COIN
from foursouls.cards.validation import InvalidCardDefinition
from foursouls.engine.events import CardDiscarded, PileObserved, StackItemCancelled
from foursouls.engine.printed_sequence import PreparedInstruction, PrintedSequence
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ChooseTarget,
    DeclineDecision,
    PassPriority,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import ItemTarget, StackItemTarget
from foursouls.rulesets.common.effects import (
    DestroyItemEffect,
    NoOpEffect,
    TreasureActivateEffect,
)
from foursouls.rulesets.common.movement import MoveCardEffect
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import complete_turn, reach_action

A, B = PlayerId("A"), PlayerId("B")
TRINKET = CardId("R20_TEST_TRINKET")


@pytest.fixture
def trinket_definition(tmp_path: Path, monkeypatch):
    fixture = tmp_path / "trinket.yaml"
    fixture.write_text("R20_TEST_TRINKET:\n  is_trinket: true\n", encoding="utf-8")
    monkeypatch.setitem(
        loot._LOOT_REGISTRY, TRINKET, loot._load_registry(fixture)[TRINKET]
    )


def _ref(instance: str, card_id: CardId) -> CardRef:
    return CardRef(InstanceId(instance), card_id)


def _game(
    *,
    responder: bool = False,
    in_play: bool = False,
    card_id: CardId = TRINKET,
    loot_cards=(),
):
    trinket = _ref("trinket", card_id)
    first = PlayerState(A, 3, 3)
    second = PlayerState(B, 3, 3)
    if in_play:
        first.items.append(ItemInPlay(trinket))
    else:
        first.hand.append(trinket)
    if responder:
        second.hand.append(_ref("bean", BUTTER_BEAN))
    game = setup_game(
        GameState.from_players([first, second]),
        loot_cards=[_ref(f"deck-{i}", card) for i, card in enumerate(loot_cards)],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(20),
        starting_hand_size=0,
        shop_size=1,
        monster_slot_count=1,
        check_conservation=True,
    )
    reach_action(game)
    if responder:
        game.state.turn_flags.extra_loot_plays[str(B)] = 1
    return game, trinket


def _step(game, command):
    assert command in [action.command for action in game.get_legal_actions()]
    return game.step(command, actor=game.acting_seat).events


def _resolve(game):
    _step(game, PassPriority())
    _step(game, PassPriority())


def test_trinket_enters_as_same_physical_item_and_destruction_returns_to_loot(
    trinket_definition,
):
    game, trinket = _game()
    _step(game, PlayLoot(trinket))
    _resolve(game)

    player = game.state.get_player(A)
    assert [item.card_ref for item in player.items] == [trinket]
    assert player.items[0].eternal is False
    assert game.zones.origins[trinket.instance_id] == "loot"
    assert game.zones.loot_discard.cards == []
    assert game.zones.treasure_discard.cards == []
    assert game.zone_identities.active_source(trinket, zone="item") is not None
    opponent_view = game.observe(B)
    assert [card.ref for card in opponent_view.players[0].items] == [trinket]
    assert opponent_view.players[0].items[0].eternal is False
    game.assert_card_conservation()

    source = game.register_play_card("item", ItemTarget(A, trinket))
    destroy = DestroyItemEffect(
        A,
        trinket,
        game.zones.treasure_discard,
        target=source,
        zone_identities=game.zone_identities,
        on_remove=lambda ref: game.retire_play_card(ref, "item"),
        log=game.log,
        zones=game.zones,
    )
    assert destroy.validate(game.state)
    destroy.apply(game.state)
    assert player.items == []
    assert game.zones.loot_discard.cards == [trinket]
    assert game.zones.treasure_discard.cards == []
    assert any(
        isinstance(event, CardDiscarded) and event.zone == "loot_discard"
        for event in game.log.events
    )
    game.assert_card_conservation()


def test_cancelled_trinket_is_discarded_without_entering_play(trinket_definition):
    game, trinket = _game(responder=True)
    _step(game, PlayLoot(trinket))
    pending = game.stack.top()
    bean = game.state.get_player(B).hand[0]
    _step(game, PassPriority())
    _step(game, PlayLoot(bean, StackItemTarget(pending.stack_id)))
    _resolve(game)

    assert any(isinstance(event, StackItemCancelled) for event in game.log.events)
    assert game.state.get_player(A).items == []
    assert trinket in game.zones.loot_discard.cards
    assert game.zone_identities.active_source(trinket, zone="item") is None
    game.assert_card_conservation()


def test_fizzled_trinket_is_discarded_without_entering_play(
    trinket_definition, monkeypatch
):
    class InvalidEffect:
        def validate(self, ctx):
            return False

        def apply(self, ctx):
            raise AssertionError("fizzled effect cannot apply")

    monkeypatch.setitem(
        loot._LOOT_REGISTRY,
        TRINKET,
        replace(
            loot._LOOT_REGISTRY[TRINKET],
            make_effect=lambda *_args, **_kwargs: InvalidEffect(),
        ),
    )
    game, trinket = _game()
    _step(game, PlayLoot(trinket))
    _resolve(game)
    assert game.state.get_player(A).items == []
    assert game.zones.loot_discard.cards == [trinket]
    game.assert_card_conservation()


def test_printed_sequence_trinket_enters_after_completed_resolution(
    trinket_definition, monkeypatch
):
    monkeypatch.setitem(
        loot._LOOT_REGISTRY,
        TRINKET,
        replace(
            loot._LOOT_REGISTRY[TRINKET],
            make_effect=lambda *_args, **_kwargs: PrintedSequence(
                (PreparedInstruction("printed", NoOpEffect()),)
            ),
        ),
    )
    game, trinket = _game()
    _step(game, PlayLoot(trinket))
    _resolve(game)
    assert [item.card_ref for item in game.state.get_player(A).items] == [trinket]
    assert game.zones.loot_discard.cards == []
    game.assert_card_conservation()


def test_trinket_item_move_preserves_loot_origin(trinket_definition):
    game, trinket = _game(in_play=True)
    source = game.register_play_card("item", ItemTarget(A, trinket))
    move = MoveCardEffect(game, source, "discard")
    assert move.validate(game.state)
    move.apply(game.state)
    assert game.zones.loot_discard.cards == [trinket]
    assert game.zones.treasure_discard.cards == []
    game.assert_card_conservation()


def test_one_use_trinket_returns_to_loot_discard(trinket_definition):
    game, trinket = _game(in_play=True)
    source = game.register_play_card("item", ItemTarget(A, trinket))
    activation = TreasureActivateEffect(
        A,
        trinket.instance_id,
        NoOpEffect(),
        True,
        game.zones.treasure_discard,
        log=game.log,
        on_remove=lambda ref: game.retire_play_card(ref, "item"),
        source_entry_id=source.zone_entry_id,
        zone_identities=game.zone_identities,
        zones=game.zones,
    )
    assert activation.validate(game.state)
    activation.apply(game.state)
    assert game.state.get_player(A).items == []
    assert game.zones.loot_discard.cards == [trinket]
    assert game.zones.treasure_discard.cards == []
    game.assert_card_conservation()


def test_known_nontrinket_loot_cannot_start_as_item(trinket_definition):
    player = PlayerState(A, 3, 3)
    player.items.append(ItemInPlay(_ref("coin", LOOT_COIN)))
    with pytest.raises(InvalidCardDefinition, match="expected treasure"):
        setup_game(
            GameState.from_players([player, PlayerState(B, 3, 3)]),
            loot_cards=[],
            treasure_cards=[],
            monster_cards=[],
            rng=RNG(20),
            starting_hand_size=0,
            shop_size=1,
            monster_slot_count=1,
        )


def test_trinket_yaml_rejects_item_text_as_loot_effect(tmp_path):
    fixture = tmp_path / "invalid-trinket.yaml"
    fixture.write_text(
        "R20_TEST_TRINKET:\n  is_trinket: true\n  effect:\n"
        "    type: gain_cents\n    amount: 1\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Trinket item abilities cannot use"):
        loot._load_registry(fixture)


def test_trinket_resolution_replays_identically(trinket_definition):
    def run():
        game, trinket = _game()
        _step(game, PlayLoot(trinket))
        _resolve(game)
        game.assert_card_conservation()
        return (
            tuple(repr(event) for event in game.log.events),
            tuple(item.card_ref for item in game.state.get_player(A).items),
            game.rng.randint(1, 2**31),
        )

    assert run() == run()


@pytest.mark.parametrize("bottom", [False, True])
def test_cains_eye_looks_privately_before_its_controllers_start_draw(bottom):
    game, trinket = _game(card_id=CardId("CAINS_EYE"), loot_cards=[LOOT_COIN] * 5)
    _step(game, PlayLoot(trinket))
    _resolve(game)
    complete_turn(game)
    assert game.state.active_player_id == B
    assert game.pending_decision is None
    reach_action(game)
    complete_turn(game)

    assert game.state.active_player_id == A
    deck = game.zones.loot_deck
    before = tuple(deck.cards)
    _resolve(game)
    assert game.observe(A).decision is not None
    assert game.observe(B).decision is None
    assert [
        event.cards
        for event in game.observe(A).events
        if isinstance(event, PileObserved)
    ] == [(before[-1],)]
    assert not any(isinstance(event, PileObserved) for event in game.observe(B).events)
    assert tuple(deck.cards) == before

    decision_type = ChooseTarget if bottom else DeclineDecision
    command = next(
        action.command
        for action in game.get_legal_actions()
        if isinstance(action.command, decision_type)
    )
    _step(game, command)
    expected_draw = before[-2] if bottom else before[-1]
    reach_action(game)
    assert expected_draw in game.state.get_player(A).hand
    if bottom:
        assert deck.cards[0] == before[-1]
    game.assert_card_conservation()


def test_cains_eye_bottoms_a_singleton_without_recycling_discard():
    game, trinket = _game(card_id=CardId("CAINS_EYE"), loot_cards=[LOOT_COIN] * 3)
    _step(game, PlayLoot(trinket))
    _resolve(game)
    complete_turn(game)
    reach_action(game)
    (coin,) = game.state.get_player(B).hand
    _step(game, PlayLoot(coin))
    _resolve(game)
    complete_turn(game)

    deck = game.zones.loot_deck
    (top,) = deck.cards
    assert game.zones.loot_discard.cards == [coin]
    _resolve(game)
    command = next(
        action.command
        for action in game.get_legal_actions()
        if isinstance(action.command, ChooseTarget)
    )
    _step(game, command)
    assert deck.cards == [top]
    assert game.zones.loot_discard.cards == [coin]
    reach_action(game)
    assert top in game.state.get_player(A).hand
    game.assert_card_conservation()


def test_continuous_deck_top_permission_tracks_current_top_and_controller(
    tmp_path, monkeypatch
):
    fixture = tmp_path / "permission.yaml"
    fixture.write_text(
        """R20_TEST_TRINKET:
  is_trinket: true
  abilities:
    - ability_id: private_top
      kind: static
      effects:
        - {type: look_at_deck_top, deck: loot}
""",
        encoding="utf-8",
    )
    monkeypatch.setitem(
        loot._LOOT_REGISTRY, TRINKET, loot._load_registry(fixture)[TRINKET]
    )
    game, trinket = _game(loot_cards=[LOOT_COIN] * 5)
    assert game.observe(A).piles[0].private_top is None
    _step(game, PlayLoot(trinket))
    _resolve(game)
    original = game.zones.loot_deck.peek()
    assert game.observe(A).piles[0].private_top.ref == original
    assert game.observe(B).piles[0].private_top is None
    complete_turn(game)
    reach_action(game)
    new_top = game.zones.loot_deck.peek()
    assert new_top != original
    assert game.observe(A).piles[0].private_top.ref == new_top
    assert game.observe(B).piles[0].private_top is None
    game.assert_card_conservation()
