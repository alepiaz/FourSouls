"""R25.5 exit: printed Base Game V2 Stoney through public commands.

Official text (https://foursouls.com/cards/b2-stoney/): HP 3, DC 0, ATK 0;
"Monsters have +1 DC."; "This can't be attacked."; "When another monster
dies, this dies."; reward 1 loot.
"""

import pytest

from foursouls.engine.conservation import physical_locations
from foursouls.engine.events import (
    CombatEntered,
    DamageDealt,
    EffectFizzled,
    MonsterDied,
    MonsterRewardsGained,
    StackItemPushed,
)
from foursouls.engine.monster_stats import arena_evasion_delta, monster_evasion
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    declare_attack,
    pass_cycle,
    place_die,
    reach_action,
    roll_and_pass,
)

P1, P2 = PlayerId("P1"), PlayerId("P2")
TRIGGER = "stoney_dies_with_another_monster"


def _ref(instance, card):
    return CardRef(InstanceId(instance), CardId(card))


def _game(monkeypatch, top_of_deck, hand=()):
    """Deal ``top_of_deck`` with its last card on top and the deck order kept."""
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    player = PlayerState(P1, 5, 5)
    player.hand.extend(hand)
    fillers = [_ref(f"filler-{i}", "DIP") for i in range(6)]
    game = setup_game(
        GameState.from_players([player, PlayerState(P2, 5, 5)]),
        loot_cards=[_ref(f"penny-{i}", "LOOT_COIN") for i in range(8)],
        treasure_cards=[],
        monster_cards=[*fillers, *top_of_deck],
        starting_hand_size=0,
        rng=RNG(42),
        check_conservation=True,
    )
    reach_action(game)
    return game


def _slot(game, instance):
    slots = game.zones.monster_slots
    return next(
        i
        for i in slots.filled_indices()
        if slots.get(i).card_ref.instance_id == instance
    )


def _evasion(game):
    return {
        monster.card.ref.instance_id: monster.evade + monster.evade_bonus
        for monster in game.observe(P1).monsters
    }


def _settle(game):
    """Pass every stacked entry and answer death penalties until the stack empties."""
    events = []
    for _ in range(60):
        decision = game.pending_decision
        if decision is not None:
            assert decision.kind is DecisionKind.DEATH_PENALTY, decision.kind
            command = game.legal_commands(actor=decision.owner_id)[0]
            events.extend(game.step(command, actor=decision.owner_id).events)
            continue
        if game.stack.empty():
            return events
        events.extend(pass_cycle(game).events)
    raise AssertionError("the stack did not settle")


def _play(game, card, instance):
    command = PlayLoot(card, game.monster_target(_slot(game, instance)))
    assert command in [action.command for action in game.get_legal_actions()]
    return [*game.step(command, actor=game.acting_seat).events, *_settle(game)]


def _deaths(events):
    return [e.card_ref.instance_id for e in events if isinstance(e, MonsterDied)]


def _discard(game):
    return sorted(card.instance_id for card in game.zones.monster_discard.cards)


@pytest.mark.parametrize("hand_size", [0, 6])
def test_stoney_is_never_an_attack_target_and_raises_every_evasion(
    monkeypatch, hand_size
):
    hand = [_ref(f"extra-{i}", "LOOT_COIN") for i in range(hand_size)]
    game = _game(
        monkeypatch, [_ref("clotty", "CLOTTY"), _ref("stoney", "STONEY")], hand
    )
    stoney_slot, clotty_slot = _slot(game, "stoney"), _slot(game, "clotty")
    # Printed DC 0 and 3, each raised by Stoney's own +1, Stoney included.
    assert _evasion(game) == {"stoney": 1, "clotty": 4}

    declare_attack(game)
    offered = [
        action
        for action in game.get_legal_actions()
        if isinstance(action.command, AttackMonster)
    ]
    assert [action.command for action in offered] == [AttackMonster(clotty_slot)]
    assert offered[0].metadata["monster_evade"] == 4
    with pytest.raises(ValueError, match="Illegal command"):
        game.step(AttackMonster(stoney_slot), actor=game.acting_seat)

    started = game.step(offered[0].command, actor=game.acting_seat)
    entered = next(e for e in started.events if isinstance(e, CombatEntered))
    assert (entered.defender_slot, entered.monster_evade) == (clotty_slot, 4)
    game.assert_card_conservation()


def test_repeated_reads_never_accumulate_arena_evasion(monkeypatch):
    game = _game(monkeypatch, [_ref("clotty", "CLOTTY"), _ref("stoney", "STONEY")])
    declare_attack(game)
    slots = game.zones.monster_slots
    monsters = {m.card_ref.instance_id: m for m in slots.slots if m is not None}
    stored = {
        name: (m.evade, m.evade_bonus, m.attack_bonus) for name, m in monsters.items()
    }

    def read():
        delta = arena_evasion_delta(slots.slots)
        return (
            _evasion(game),
            {
                name: monster_evasion(m, arena_delta=delta)
                for name, m in monsters.items()
            },
            [
                (action.key, action.metadata.get("monster_evade"))
                for action in game.get_legal_actions()
            ],
        )

    first = read()
    assert first[1] == {"stoney": 1, "clotty": 4}
    assert all(read() == first for _ in range(25))
    assert {
        name: (m.evade, m.evade_bonus, m.attack_bonus) for name, m in monsters.items()
    } == stored


def test_stoney_takes_noncombat_damage_and_keeps_its_aura(monkeypatch):
    bomb = _ref("bomb", "BOMB!")
    game = _game(
        monkeypatch, [_ref("clotty", "CLOTTY"), _ref("stoney", "STONEY")], [bomb]
    )
    stoney = game.zones.monster_slots.get(_slot(game, "stoney"))

    events = _play(game, bomb, "stoney")

    (dealt,) = [e for e in events if isinstance(e, DamageDealt)]
    assert (dealt.target_card_ref.instance_id, dealt.amount) == ("stoney", 1)
    assert stoney.current_hp == 2 and stoney.is_alive()
    assert _deaths(events) == []
    assert _evasion(game) == {"stoney": 1, "clotty": 4}
    game.assert_card_conservation()


def test_destroyed_stoney_pays_one_loot_and_takes_its_aura_away(monkeypatch):
    bomb = _ref("bomb", "GOLD_BOMB!!")
    game = _game(
        monkeypatch, [_ref("clotty", "CLOTTY"), _ref("stoney", "STONEY")], [bomb]
    )
    player = game.state.get_player(P1)
    hand, cents = len(player.hand), player.cents

    events = _play(game, bomb, "stoney")

    # Its own death never triggers it, and Clotty is untouched.
    assert _deaths(events) == ["stoney"]
    assert not any(
        isinstance(e, StackItemPushed) and TRIGGER in e.label for e in events
    )
    assert (len(player.hand), player.cents) == (hand - 1 + 1, cents)
    assert _discard(game) == ["stoney"]
    assert game.zones.monster_slots.get(_slot(game, "clotty")).current_hp == 2
    evasion = _evasion(game)
    assert "stoney" not in evasion
    # Printed values only: Clotty DC 3 and the refilled Dip DC 4.
    assert evasion.pop("clotty") == 3
    assert set(evasion.values()) == {4}
    game.assert_card_conservation()


@pytest.mark.parametrize("kill", ["loot", "combat"])
def test_stoney_dies_when_another_monster_dies(monkeypatch, kill):
    bomb = _ref("bomb", "GOLD_BOMB!!")
    game = _game(
        monkeypatch, [_ref("clotty", "CLOTTY"), _ref("stoney", "STONEY")], [bomb]
    )
    player = game.state.get_player(P1)
    hand, cents = len(player.hand), player.cents

    if kill == "loot":
        events = _play(game, bomb, "clotty")
        expected_hand = hand - 1 + 1
    else:
        # Clotty has 2 HP and DC 4 under Stoney; two hits with 1 ATK kill it.
        monkeypatch.setattr(RNG, "roll_d6", lambda _: 6)
        events = list(choose_attack(game, AttackMonster(_slot(game, "clotty"))).events)
        events += roll_and_pass(game).events
        events += roll_and_pass(game).events
        events += _settle(game)
        expected_hand = hand + 1

    assert _deaths(events) == ["clotty", "stoney"]
    # Stoney's death is a respondable triggered ability, pushed once.
    pushed = [
        e for e in events if isinstance(e, StackItemPushed) and TRIGGER in e.label
    ]
    assert len(pushed) == 1
    rewards = sorted(
        e.card_ref.instance_id for e in events if isinstance(e, MonsterRewardsGained)
    )
    assert rewards == ["clotty", "stoney"]
    assert player.cents == cents + 4
    assert len(player.hand) == expected_hand
    assert _discard(game) == ["clotty", "stoney"]
    assert len(game.zones.monster_slots.filled_indices()) == 2
    assert set(_evasion(game).values()) == {4}
    game.assert_card_conservation()


def test_two_stoneys_each_die_once_and_pay_once(monkeypatch):
    bomb = _ref("bomb", "GOLD_BOMB!!")
    game = _game(
        monkeypatch,
        [_ref("stoney-b", "STONEY"), _ref("stoney-a", "STONEY")],
        [bomb],
    )
    # Two sources stack: printed DC 0 plus 2.
    assert _evasion(game) == {"stoney-a": 2, "stoney-b": 2}
    player = game.state.get_player(P1)
    hand = len(player.hand)

    events = _play(game, bomb, "stoney-a")

    assert _deaths(events) == ["stoney-a", "stoney-b"]
    assert len(player.hand) == hand - 1 + 2
    assert _discard(game) == ["stoney-a", "stoney-b"]
    assert set(_evasion(game).values()) == {4}
    game.assert_card_conservation()


def test_only_the_deck_can_be_attacked_while_every_slot_holds_stoney(monkeypatch):
    game = _game(monkeypatch, [_ref("stoney-b", "STONEY"), _ref("stoney-a", "STONEY")])
    declare_attack(game)
    assert [action.command for action in game.get_legal_actions()] == [
        AttackMonsterDeck()
    ]


def test_revealed_stoney_is_placed_and_the_attack_ends_before_combat(monkeypatch):
    game = _game(
        monkeypatch,
        [_ref("stoney", "STONEY"), _ref("clotty", "CLOTTY"), _ref("dip", "DIP")],
    )
    target = _slot(game, "dip")
    assert _evasion(game) == {"dip": 4, "clotty": 3}

    events = list(choose_attack(game, AttackMonsterDeck()).events)
    revealed = game.pending_deck_attack
    assert revealed is not None and revealed.instance_id == "stoney"
    events += game.step(PlaceRevealedMonster(target), actor=game.acting_seat).events
    events += _settle(game)

    assert not any(isinstance(e, CombatEntered) for e in events)
    assert game.combat is None
    assert game.pending_deck_attack is None
    assert game.state.turn_flags.attacks_used == 1
    assert game.zones.monster_slots.get(target).card_ref.instance_id == "stoney"
    # Stoney covers the Dip, which no longer contributes or is shown.
    assert _evasion(game) == {"stoney": 1, "clotty": 4}
    game.assert_card_conservation()


def test_covered_stoney_survives_the_death_of_its_cover(monkeypatch):
    game = _game(
        monkeypatch,
        [_ref("clotty", "CLOTTY"), _ref("dip", "DIP"), _ref("stoney", "STONEY")],
    )
    stoney_slot = _slot(game, "stoney")
    stoney = game.zones.monster_slots.get(stoney_slot)
    assert _evasion(game) == {"stoney": 1, "dip": 5}

    events = list(choose_attack(game, AttackMonsterDeck()).events)
    assert game.pending_deck_attack.instance_id == "clotty"
    events += game.step(
        PlaceRevealedMonster(stoney_slot), actor=game.acting_seat
    ).events
    # Covered, Stoney neither contributes nor can be targeted.
    assert _evasion(game) == {"clotty": 3, "dip": 4}
    entered = next(e for e in events if isinstance(e, CombatEntered))
    assert entered.monster_evade == 3

    monkeypatch.setattr(RNG, "roll_d6", lambda _: 6)
    events += roll_and_pass(game).events
    events += roll_and_pass(game).events
    events += _settle(game)

    # Its ability was not in play when Clotty died, so it does not trigger.
    assert _deaths(events) == ["clotty"]
    assert not any(
        isinstance(e, StackItemPushed) and TRIGGER in e.label for e in events
    )
    restored = game.zones.monster_slots.get(stoney_slot)
    assert restored.card_ref == stoney.card_ref and restored.current_hp == 3
    assert _evasion(game) == {"stoney": 1, "dip": 5}
    game.assert_card_conservation()


def _attack(game):
    return {
        monster.card.ref.instance_id: monster.attack + monster.attack_bonus
        for monster in game.observe(P1).monsters
    }


def test_gaper_granted_attack_outlives_the_departed_stoney_aura(monkeypatch):
    """The continuous aura leaves with Stoney; a granted buff stays on its recipient.

    The surviving-recipient case where Cursed Gaper itself leaves is covered by
    test_gaper_off_turn_modified_roll_binds_current_group_and_expires.
    """
    bomb = _ref("bomb", "GOLD_BOMB!!")
    game = _game(
        monkeypatch, [_ref("gaper", "CURSED_GAPER"), _ref("stoney", "STONEY")], [bomb]
    )
    gaper = game.zones.monster_slots.get(_slot(game, "gaper"))
    assert _evasion(game) == {"stoney": 1, "gaper": 5}
    assert _attack(game) == {"stoney": 0, "gaper": 1}

    # A finalized 4 misses Gaper's DC 4 + 1 and grants every monster +1 ATK.
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 4)
    choose_attack(game, AttackMonster(_slot(game, "gaper")))
    place_die(game)
    _settle(game)
    assert game.combat is not None
    assert _attack(game) == {"stoney": 1, "gaper": 2}

    events = _play(game, bomb, "stoney")

    assert _deaths(events) == ["stoney"]
    assert gaper.attack_bonus == 1
    attack, evasion = _attack(game), _evasion(game)
    # Gaper keeps its granted ATK and loses the departed aura at once.
    assert (attack.pop("gaper"), evasion.pop("gaper")) == (2, 4)
    # The refilled Dip entered after the grant, with no aura in play: printed values.
    assert (set(attack.values()), set(evasion.values())) == ({1}, {4})
    game.assert_card_conservation()


@pytest.mark.parametrize("first", ["clotty", "stoney"])
def test_group_damage_kills_and_pays_each_monster_once(monkeypatch, first):
    """Mama Mega damages Clotty and Stoney one at a time, in the chosen order."""
    monkeypatch.setattr(RNG, "shuffle", lambda *_: None)
    player = PlayerState(P1, 5, 5)
    mama = _ref("mama", "MAMA_MEGA")
    player.gain_treasure(mama)
    fillers = [_ref(f"filler-{i}", "DIP") for i in range(6)]
    game = setup_game(
        GameState.from_players([player, PlayerState(P2, 5, 5)]),
        loot_cards=[_ref(f"penny-{i}", "LOOT_COIN") for i in range(8)],
        treasure_cards=[],
        monster_cards=[*fillers, _ref("clotty", "CLOTTY"), _ref("stoney", "STONEY")],
        starting_hand_size=0,
        rng=RNG(42),
        check_conservation=True,
    )
    reach_action(game)
    hand, cents = len(player.hand), player.cents

    game.step(ActivateItem(mama.instance_id), actor=game.acting_seat)
    pass_cycle(game)
    (choice,) = [
        command
        for command in game.legal_commands(actor=P1)
        if command.target.card_ref.instance_id == first
    ]
    events = [*game.step(choice, actor=P1).events, *_settle(game)]

    triggers = [
        e for e in events if isinstance(e, StackItemPushed) and TRIGGER in e.label
    ]
    fizzled = [e.label for e in events if isinstance(e, EffectFizzled)]
    hits = [
        e.target_card_ref.instance_id
        for e in events
        if isinstance(e, DamageDealt) and e.target_card_ref is not None
    ]
    if first == "clotty":
        # Stoney dies to its own trigger. The damage waiting for it fizzles and
        # does not reach the monster that refilled its slot.
        assert _deaths(events) == ["clotty", "stoney"]
        assert (hits, len(triggers), fizzled) == (["clotty"], 1, ["AbilityDamage"])
    else:
        assert _deaths(events) == ["stoney", "clotty"]
        assert (hits, triggers, fizzled) == (["stoney", "clotty"], [], [])
    slots = game.zones.monster_slots
    refills = [slots.get(index) for index in slots.filled_indices()]
    assert all(monster.current_hp == monster.base_hp for monster in refills)
    rewards = sorted(
        e.card_ref.instance_id for e in events if isinstance(e, MonsterRewardsGained)
    )
    assert rewards == ["clotty", "stoney"]
    assert (player.cents, len(player.hand)) == (cents + 4, hand + 1)
    assert _discard(game) == ["clotty", "stoney"]
    game.assert_card_conservation()


def test_stoney_shared_death_replays_identically(monkeypatch):
    monkeypatch.setattr(RNG, "roll_d6", lambda _: 6)

    def run():
        game = _game(monkeypatch, [_ref("clotty", "CLOTTY"), _ref("stoney", "STONEY")])
        events = list(choose_attack(game, AttackMonster(_slot(game, "clotty"))).events)
        events += roll_and_pass(game).events
        events += roll_and_pass(game).events
        events += _settle(game)
        game.assert_card_conservation()
        return tuple(events), game.observe(P1), tuple(physical_locations(game))

    first = run()
    assert _deaths(first[0]) == ["clotty", "stoney"]
    assert run() == first
