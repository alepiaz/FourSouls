"""R27.2-3: what the table of the page shows on and beside the cards."""

from dataclasses import replace

import pytest

from agents.combat_bot import choose_command
from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY
from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.engine.rng import RNG
from foursouls.gui.scene import draw
from foursouls.hosting import new_table
from foursouls.model.commands import EndTurn
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, PlayerId
from foursouls.rulesets.common.setup import setup_game
from foursouls.saves import Setup
from tests.acceptance.test_combat_preview import setup as combat_setup
from tests.acceptance.test_r25_limits import card, limits  # noqa: F401 (fixture)
from tests.roll_support import reach_action


def table(seed=3, profile="mixed-edition-demo-3c"):
    return new_table(Setup(profile, seed, ("Ann", "Bob"), {})).game


def scenes(game, steps=2_000):
    """Play a game with the combat bot, and draw every table of its players."""
    for _ in range(steps):
        seat = game.acting_seat
        view = game.observe(seat)
        yield view, draw(view, 1)
        if game.game_over:
            return
        game.step(choose_command(view), actor=seat)


def test_the_cards_carry_the_current_numbers_and_the_souls_add_up():
    seen = set()
    for view, scene in scenes(table()):
        for player, seat in zip(view.players, scene.players, strict=True):
            character, *others = seat.cards
            attack = player.attack + player.attack_bonus
            assert [(n.kind, n.value, n.low) for n in character.numbers] == [
                ("hp", str(player.hp), player.hp < player.max_hp),
                ("attack", str(attack), False),
            ]
            assert f"HP {player.hp}/{player.max_hp}, attack {attack}" in character.note
            souls = [spot for spot in others if spot.worth]
            assert [spot.look for spot in souls] == ["soul"] * len(player.souls)
            assert sum(spot.worth for spot in souls) == player.soul_total == seat.souls
            assert (seat.cents, seat.hand) == (player.cents, player.hand_size)
            assert seat.hand_limit == player.hand_limit
            assert seat.acting == (view.acting == player.seat and not view.game_over)
            seen.update("soul" for _ in souls)
            seen.update("low" for n in character.numbers if n.low)
        for monster, spot in zip(view.monsters, scene.monsters, strict=True):
            if not monster.is_event:
                hp = spot.numbers[0]
                assert (hp.value, hp.low) == (
                    str(monster.hp),
                    monster.hp < monster.max_hp,
                )
                assert f"HP {monster.hp}/{monster.max_hp}" in spot.note
        for pile, deck, discard in zip(
            view.piles, scene.piles, scene.discards, strict=True
        ):
            assert (deck.size, discard.size) == (pile.size, len(pile.discard))
            assert deck.note in deck.details and discard.details.endswith(
                f"{len(pile.discard)} card{'' if len(pile.discard) == 1 else 's'}"
            )
            assert discard.face == ((pile.discard[-1].name,) if pile.discard else ())
    assert seen == {"soul", "low"}


def test_no_card_says_that_it_is_charged_or_exhausted():
    turned = 0
    for _view, scene in scenes(table(9)):
        for seat in scene.players:
            for spot in seat.cards:
                assert not {"charged", "exhausted"} & set(spot.face)
                if spot.look == "exhausted":
                    turned += 1
                    assert "exhausted" in spot.note  # a screen reader is told
    assert turned


def test_a_target_that_is_a_player_is_their_character():
    seen = 0
    for _view, scene in scenes(table(9), steps=400):
        characters = {seat.cards[0].place for seat in scene.players}
        for offer in scene.offers:
            assert not offer.at.startswith("player:")
            assert not offer.to.startswith("player:")
            seen += offer.to in characters
    assert seen


def test_a_soul_counts_what_its_card_says(monkeypatch):
    """No registered card counts two yet, so one is made to."""
    definition = replace(MONSTERS[CardId("FLY")], soul_value=2)
    monkeypatch.setitem(MONSTERS, CardId("FLY"), definition)
    bonus = next(iter(BONUS_SOUL_REGISTRY))
    game = table()
    seat = game.acting_seat
    game.state.get_player(seat).souls += [card("two", "FLY"), card("bonus", bonus)]
    own = next(s for s in draw(game.observe(seat), 1).players if s.you)
    two, named = [spot for spot in own.cards if spot.worth]
    assert (two.worth, two.face, named.worth) == (2, (), 1)
    assert two.note == "soul worth 2"
    assert named.face == (named.name,)
    assert own.souls == 3 == game.soul_total(seat)


def test_the_hand_limit_on_the_table_is_the_one_of_the_engine(limits):  # noqa: F811
    active = PlayerState(PlayerId("P1"), 2, 2)
    other = PlayerState(PlayerId("P2"), 2, 2)
    active.gain_treasure(limits)
    game = setup_game(
        GameState.from_players([active, other]),
        loot_cards=[card(f"coin-{i}", "LOOT_COIN") for i in range(11)],
        treasure_cards=[],
        monster_cards=[],
        rng=RNG(42),
        starting_hand_size=11,
        check_conservation=True,
    )
    reach_action(game)
    # Both players see it: the item that changes it is on the table.
    for viewer in (active.player_id, other.player_id):
        mine, theirs = draw(game.observe(viewer), 1).players
        assert (mine.hand, mine.hand_limit, theirs.hand_limit) == (11, 8, 10)
        assert "loot in hand 11 of 8" in mine.stats
    assert any(
        isinstance(action.command, EndTurn)
        for action in game.get_legal_actions(actor=active.player_id)
    )


@pytest.mark.parametrize(
    ("monster", "die", "attack", "kept", "ghost"),
    [
        ("STONEY", "Ø", "Ø", False, False),
        ("LITTLE_HORN", "6", "1", False, True),
        ("MONSTRO", "4+", "1", True, True),
        ("CLOTTY", "3+", "1", True, False),  # no soul
    ],
)
def test_a_die_and_a_soul_symbol_are_as_the_card_prints_them(
    monkeypatch, monster, die, attack, kept, ghost
):
    game = combat_setup(monkeypatch, [6], monster=CardId(monster))
    (spot,) = draw(game.observe(game.acting_seat), 1).monsters
    assert [number.value for number in spot.numbers[1:]] == [die, attack]
    assert (spot.numbers[1].kept, spot.ghost) == (kept, ghost)
