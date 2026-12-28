"""R17.3: who a waiting effect will damage, which mode was chosen, what a choice asks.

Every scenario runs through setup_game() and the offered commands.
"""

from dataclasses import asdict, replace

import pytest

from foursouls.cards.loot import _LOOT_REGISTRY, BLANK_RUNE, BOMB_BANG, DIME, LOOT_COIN
from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.cards.monsters import CLOTTY, FLY, THE_DUKE_OF_FLIES
from foursouls.cards.names import pretty_name
from foursouls.cards.treasures import (
    DRY_BABY,
    EYE_OF_GREED,
    MAMA_MEGA,
    TREASURE_REGISTRY,
    _load_registry,
)
from foursouls.cli.render import render_board
from foursouls.engine.decision_prompts import _PLAIN, _selector_text
from foursouls.engine.events import DamageWouldBeDealt
from foursouls.engine.observation import DAMAGE_KINDS
from foursouls.engine.rng import RNG
from foursouls.model.abilities import ChoiceSelector, ModifyEventAmountEffect
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    ChooseTarget,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlayLoot,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.target import (
    ItemTarget,
    MonsterTarget,
    PileTarget,
    PlayerTarget,
    SoulTarget,
)
from foursouls.rulesets.common.curses import CURSE_ENTRY
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import choose_attack, pass_cycle, reach_action

A, B, C = (PlayerId(name) for name in "ABC")
GOLD_BOMB = CardId("GOLD_BOMB!!")
SACK_HEAD, INCUBUS = CardId("SACK_HEAD"), CardId("INCUBUS")
PAID = CardId("PAID_PROMPT_FIXTURE")
DECLINED = "Declining leaves it on top"


def ref(name, card):
    return CardRef(InstanceId(name), CardId(card))


def make(
    monkeypatch,
    *,
    seats=(A, B),
    items=(),
    hands=(),
    souls=(),
    monsters=(FLY,),
    hp=5,
    face=6,
    spare=LOOT_COIN,
    refills=(),
):
    """Seat cards by name, for example ``items=[(A, "SACK_HEAD")]``."""
    players = {seat: PlayerState(seat, hp, hp, cents=10) for seat in seats}
    for index, (seat, card) in enumerate(items):
        players[seat].gain_treasure(ref(f"item-{index}", card))
    for index, (seat, card) in enumerate(hands):
        players[seat].hand.append(ref(f"hand-{index}", card))
    for index, (seat, card) in enumerate(souls):
        players[seat].souls.append(ref(f"soul-{index}", card))
    monkeypatch.setattr(RNG, "shuffle", lambda self, cards: None)
    monkeypatch.setattr(RNG, "roll_d6", lambda self: face)
    game = setup_game(
        GameState.from_players(list(players.values())),
        loot_cards=[ref(f"loot-{n}", spare) for n in range(12)],
        treasure_cards=[ref(f"treasure-{n}", DRY_BABY) for n in range(6)],
        monster_cards=[
            *(ref(f"spare-{n}", CLOTTY) for n in range(4)),
            *(ref(f"refill-{n}", card) for n, card in enumerate(reversed(refills))),
            *(ref(f"monster-{n}", card) for n, card in enumerate(monsters)),
        ],
        rng=RNG(seed=0),
        starting_hand_size=0,
        monster_slot_count=len(monsters),
        check_conservation=True,
    )
    reach_action(game)
    return game


def offer(game, matches):
    """Step the first offered command that ``matches`` accepts."""
    actor = game.acting_seat
    command = next(
        action.command
        for action in game.get_legal_actions(actor=actor)
        if matches(action.command)
    )
    game.step(command, actor=actor)
    return command


def play(game, card, target=None):
    return offer(
        game,
        lambda c: (
            isinstance(c, PlayLoot)
            and c.card_ref.card_id == card
            and (target is None or c.target == target)
        ),
    )


def use(game, ability=None, target=None):
    return offer(
        game,
        lambda c: (
            isinstance(c, ActivateItem)
            and (ability is None or c.ability_id == ability)
            and (target is None or c.target == target)
        ),
    )


def reach_decision(game):
    for _ in range(40):
        if game.pending_decision is not None:
            return game.observe(game.acting_seat).decision
        game.step(PassPriority(), actor=game.acting_seat)
    raise AssertionError("no decision was asked")


def reach_damage(game):
    for _ in range(40):
        if waiting(game):
            return
        game.step(PassPriority(), actor=game.acting_seat)
    raise AssertionError("no damage reached the stack")


def waiting(game, viewer=A):
    """Damage entries, the next one to resolve first."""
    stack = game.observe(viewer).stack
    return [entry for entry in reversed(stack) if entry.kind in DAMAGE_KINDS]


def stack_text(game, viewer=A):
    board = render_board(game.observe(viewer))
    return board.split("Stack (top first)\n")[1]


# ── Damage targets ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("seats", [(A, B), (A, B, C)], ids=["two", "three"])
def test_each_blank_rune_entry_names_its_own_target(monkeypatch, seats):
    game = make(monkeypatch, seats=seats, hands=[(A, BLANK_RUNE)], face=3)
    play(game, BLANK_RUNE)
    reach_damage(game)
    for viewer in seats:
        targets = [entry.targets for entry in waiting(game, viewer)]
        assert targets == [(PlayerTarget(seat),) for seat in seats]
        rows = [r for r in stack_text(game, viewer).splitlines() if "damage" in r]
        assert [row.rsplit(" → ", 1)[1] for row in rows] == list(seats)


def test_mama_mega_entries_name_monsters_then_players(monkeypatch):
    game = make(monkeypatch, items=[(A, MAMA_MEGA)], monsters=(CLOTTY, CLOTTY))
    use(game)
    assert reach_decision(game).prompt == (
        "Mama Mega: choose the next monster to take damage, before the players"
    )
    first = offer(game, lambda c: c.target.slot_index == 1).target
    second = game.monster_target(0)
    expected = [(first,), (second,), (PlayerTarget(A),), (PlayerTarget(B),)]
    assert [entry.targets for entry in waiting(game, B)] == expected
    text = stack_text(game, B)
    assert text.index("Clotty (position 2)") < text.index("Clotty (position 1)")


@pytest.mark.parametrize("face", [6, 1], ids=["hit", "miss"])
def test_combat_damage_names_the_side_that_takes_it(monkeypatch, face):
    game = make(monkeypatch, monsters=(CLOTTY,), face=face)
    choose_attack(game, AttackMonster(0))
    reach_damage(game)
    (entry,) = waiting(game, B)
    expected = game.monster_target(0) if face == 6 else PlayerTarget(A)
    assert entry.targets == (expected,)


def test_damage_to_a_monster_that_left_never_names_its_replacement(monkeypatch):
    """Mama Mega waits while a bomb kills its first target and the slot refills."""
    game = make(monkeypatch, items=[(A, MAMA_MEGA)], hands=[(A, GOLD_BOMB)])
    old = game.monster_target(0)
    use(game)
    reach_damage(game)
    assert waiting(game)[0].targets == (old,)
    play(game, GOLD_BOMB, old)
    while game.zones.monster_slots.get(0) is None or (
        game.monster_target(0).card_ref == old.card_ref
    ):
        pass_cycle(game)
    entry = waiting(game, B)[0]
    assert entry.targets == ()
    assert "→ no one, it no longer applies" in stack_text(game, B)
    assert game.monster_target(0).card_ref.card_id == CLOTTY


def test_a_damage_entry_keeps_its_target_while_it_resolves(monkeypatch):
    """The Duke of Flies rolls before the damage, so the entry waits resolving."""
    game = make(
        monkeypatch, hands=[(A, BOMB_BANG)], monsters=(THE_DUKE_OF_FLIES,), face=2
    )
    target = game.monster_target(0)
    play(game, BOMB_BANG, target)
    reach_damage(game)
    while not waiting(game)[0].resolving:
        game.step(PassPriority(), actor=game.acting_seat)
    assert waiting(game, B)[0].targets == (target,)


# ── Chosen modes ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("deck", ["loot", "monster", "treasure"])
def test_sack_head_names_the_chosen_deck(monkeypatch, deck):
    game = make(monkeypatch, items=[(A, SACK_HEAD)])
    use(game, f"sack_head_{deck}")
    (entry,) = game.observe(B).stack
    assert f"the top card of the {deck} deck" in entry.mode
    others = {"loot", "monster", "treasure"} - {deck}
    assert not any(f"{other} deck" in entry.mode for other in others)
    assert f"Sack Head · A [activated ability]\n    Chosen: {entry.mode}" in (
        stack_text(game, B)
    )


def test_incubus_names_the_chosen_mode(monkeypatch):
    modes = {}
    for ability in ("inspect_and_swap", "loot_and_return"):
        game = make(monkeypatch, items=[(A, INCUBUS)], hands=[(B, DIME)])
        use(game, ability)
        (entry,) = game.observe(B).stack
        modes[ability] = entry.mode
        assert f"Chosen: {entry.mode}" in stack_text(game, B)
    assert modes["inspect_and_swap"].startswith("Inspect a hand privately")
    assert modes["loot_and_return"].startswith("Draw one loot card")


def test_an_item_with_one_ability_shows_no_mode(monkeypatch):
    game = make(monkeypatch, items=[(A, MAMA_MEGA)])
    use(game)
    assert [entry.mode for entry in game.observe(A).stack] == [""]
    assert "Chosen:" not in stack_text(game)


# ── Decisions: one scenario for each kind, and for each instruction ──────────


def _death(game):
    play(game, GOLD_BOMB, PlayerTarget(A))


def _kill(game):
    play(game, GOLD_BOMB, game.monster_target(0))


def _attack(game):
    choose_attack(game, AttackMonster(0))


def _replace_damage(game):
    """No two production replacements compete here, so copy the Duke's twice."""
    (duke,) = game.event_dispatcher.subscriptions_for(DamageWouldBeDealt)
    definition = duke.ability.definition.model_copy(
        update={"conditions": (), "effects": (ModifyEventAmountEffect(delta=-1),)}
    )
    for name in ("first", "second"):
        ability = replace(duke.ability, instance_id=name, definition=definition)
        game.event_dispatcher.subscribe(DamageWouldBeDealt, ability)
    play(game, BOMB_BANG, PlayerTarget(B))


def _end_turn(game):
    offer(game, lambda c: isinstance(c, EndTurn))


def _use(ability=None, target=None):
    return lambda game: use(game, ability, target)


PAY = "Paid Fixture: pay the cost, choose"
CANCEL = "Declining cancels the activation"
EXCHANGE = (
    "Incubus: choose a loot card to take from B's hand, in exchange for one of "
    "yours. Declining keeps both hands as they are"
)
DEEPER = (
    "We Need To Go Deeper!: choose a monster from the discard to put on the "
    "monster deck. The first one chosen ends on top. Declining ends the choice"
)
ORDER = "put the cards back on the {} deck, top card first ({} of 4)"

# name: (setup, first step, [(kind, owner, prompt, options, can be declined)])
SCENARIOS = {
    "trigger-order": (
        {"items": [(A, EYE_OF_GREED), (A, EYE_OF_GREED)], "face": 5},
        _attack,
        [
            (
                DecisionKind.TRIGGER_ORDER,
                A,
                "Several abilities triggered together: "
                "choose which one goes on the stack next",
                2,
                False,
            )
        ],
    ),
    "replacement-order": (
        {"hands": [(A, BOMB_BANG)], "monsters": (THE_DUKE_OF_FLIES,)},
        _replace_damage,
        [
            (
                DecisionKind.REPLACEMENT_ORDER,
                B,
                "Several effects change the same event: choose which one applies next",
                2,
                False,
            )
        ],
    ),
    "death-penalty": (
        {
            "hp": 2,
            "items": [(A, EYE_OF_GREED), (A, SACK_HEAD)],
            "hands": [(A, GOLD_BOMB), (A, DIME), (A, LOOT_COIN)],
        },
        _death,
        [
            (
                DecisionKind.DEATH_PENALTY,
                A,
                "Death penalty: choose an item to destroy",
                2,
                False,
            ),
            (
                DecisionKind.DEATH_PENALTY,
                A,
                "Death penalty: choose a loot card to discard",
                3,
                False,
            ),
        ],
    ),
    "hand-limit": (
        {"hands": [(A, LOOT_COIN)] * 11},
        _end_turn,
        [
            (
                DecisionKind.HAND_LIMIT,
                A,
                "End of turn, hand limit 10: choose a loot card to discard (2 to go)",
                12,
                False,
            ),
            (
                DecisionKind.HAND_LIMIT,
                A,
                "End of turn, hand limit 10: choose a loot card to discard (1 to go)",
                11,
                False,
            ),
        ],
    ),
    "item-payment": (
        {"items": [(A, PAID), *[(A, DRY_BABY)] * 3]},
        _use("pay"),
        [
            (
                DecisionKind.DESTROY_PAYMENT_ITEM,
                A,
                f"{PAY} an item to destroy (1 of 2). {CANCEL}",
                4,
                True,
            ),
            (
                DecisionKind.DESTROY_PAYMENT_ITEM,
                A,
                f"{PAY} an item to destroy (2 of 2). {CANCEL}",
                3,
                True,
            ),
            (
                DecisionKind.GIVE_PAYMENT_ITEM,
                A,
                f"{PAY} an item to give. {CANCEL}",
                2,
                True,
            ),
            (
                DecisionKind.ITEM_PAYMENT_RECIPIENT,
                A,
                f"{PAY} the player who receives what you give. {CANCEL}",
                1,
                True,
            ),
        ],
    ),
    "wizoob": (
        {
            "hands": [(A, GOLD_BOMB)],
            "monsters": ("WIZOOB",),
            "souls": [(A, "MONSTRO"), (A, "MONSTRO")],
        },
        _kill,
        [
            (
                DecisionKind.TARGET,
                A,
                "Wizoob: choose the player who must destroy one of their souls",
                2,
                False,
            ),
            (DecisionKind.TARGET, A, "Wizoob: choose a soul to destroy", 2, False),
        ],
    ),
    "death": (
        {"hands": [(A, GOLD_BOMB)], "monsters": ("DEATH",)},
        _kill,
        [(DecisionKind.TARGET, A, "Death: choose a player to kill", 2, False)],
    ),
    "mulliboom": (
        {"hands": [(A, GOLD_BOMB)], "monsters": ("MULLIBOOM",)},
        _kill,
        [
            (
                DecisionKind.TARGET,
                A,
                "Mulliboom: choose the player who takes 3 damage",
                2,
                False,
            )
        ],
    ),
    "greedling": (
        {"hands": [(A, GOLD_BOMB)], "monsters": ("GREEDLING",)},
        _kill,
        [
            (
                DecisionKind.TARGET,
                A,
                "Greedling: choose the player who loses 7¢",
                2,
                False,
            )
        ],
    ),
    "dank-globin": (
        {
            "hands": [(A, GOLD_BOMB), (A, DIME), (A, DIME)],
            "monsters": ("DANK_GLOBIN",),
        },
        _kill,
        [
            (
                DecisionKind.TARGET,
                A,
                "Dank Globin: choose the player who discards 2 loot cards",
                2,
                False,
            ),
            (
                DecisionKind.TARGET,
                A,
                "Dank Globin: choose a loot card to discard",
                3,  # the two in hand and the one drawn at the start of the turn
                False,
            ),
        ],
    ),
    "lucky-foot": (
        {"items": [(A, "LUCKY_FOOT")], "hands": [(A, BLANK_RUNE)], "face": 4},
        lambda game: (play(game, BLANK_RUNE), pass_cycle(game), use(game)),
        [
            (
                DecisionKind.TARGET,
                A,
                "Lucky Foot: choose the change to A's non-attack roll, now 4",
                3,
                False,
            )
        ],
    ),
    "mini-mush": (
        {"items": [(A, "MINI_MUSH")], "face": 4},
        lambda game: (_attack(game), pass_cycle(game), use(game)),
        [
            (
                DecisionKind.TARGET,
                A,
                "Mini Mush: choose the change to A's attack roll, now 4",
                3,
                False,
            )
        ],
    ),
    "godhead": (
        {"items": [(A, "GODHEAD")], "face": 4},
        lambda game: (_attack(game), pass_cycle(game), use(game)),
        [
            (
                DecisionKind.TARGET,
                A,
                "Godhead: choose the new value of A's attack roll, now 4",
                2,
                False,
            )
        ],
    ),
    "remote-detonator": (
        {"items": [(A, "REMOTE_DETONATOR"), (B, DRY_BABY)]},
        _use(),
        [
            (
                DecisionKind.TARGET,
                seat,
                "Remote Detonator: vote for an item to destroy. A tie destroys nothing",
                4,  # two items and two shop slots
                False,
            )
            for seat in (A, B)
        ],
    ),
    "incubus-swap": (
        {"items": [(A, INCUBUS)], "hands": [(A, DIME), (B, DIME), (B, LOOT_COIN)]},
        _use("inspect_and_swap", PlayerTarget(B)),
        [
            (DecisionKind.TARGET, A, EXCHANGE, 2, True),
            (
                DecisionKind.TARGET,
                A,
                "Incubus: choose the loot card from your hand to give in exchange",
                2,
                False,
            ),
        ],
    ),
    "incubus-return": (
        {"items": [(A, INCUBUS)]},
        _use("loot_and_return"),
        [
            (
                DecisionKind.TARGET,
                A,
                "Incubus: choose a loot card from your hand to put on top of the "
                "loot deck",
                2,
                False,
            )
        ],
    ),
    "sack-head": (
        {"items": [(A, SACK_HEAD)]},
        _use("sack_head_monster"),
        [
            (
                DecisionKind.TARGET,
                A,
                "Sack Head: choose the top card of the monster deck to put it on "
                f"the bottom. {DECLINED}",
                1,
                True,
            )
        ],
    ),
    "the-compass": (
        {"items": [(A, "THE_COMPASS")]},
        _end_turn,
        [
            (
                DecisionKind.TARGET,
                A,
                f"The Compass: {ORDER.format('loot', step)}",
                5 - step,
                False,
            )
            for step in (1, 2, 3)
        ],
    ),
    "the-blue-map": (
        {"items": [(A, "THE_BLUE_MAP")]},
        _end_turn,
        [
            (
                DecisionKind.TARGET,
                A,
                f"The Blue Map: {ORDER.format('treasure', 1)}. "
                "Declining leaves the order as it is",
                4,
                True,
            ),
            (
                DecisionKind.TARGET,
                A,
                f"The Blue Map: {ORDER.format('treasure', 2)}",
                3,
                False,
            ),
        ],
    ),
}


@pytest.fixture
def paid_item(tmp_path, monkeypatch):
    """No production item is paid with other items, so load one from YAML."""
    path = tmp_path / "paid.yaml"
    path.write_text(
        f"""
{PAID}:
  name: Paid Fixture
  activations:
    - ability_id: pay
      costs:
        - {{type: destroy_items, amount: 2}}
        - {{type: give_items, amount: 1}}
      effect:
        type: printed_sequence
        instructions: [{{type: draw_controller_loot}}]
""",
        encoding="utf8",
    )
    monkeypatch.setitem(TREASURE_REGISTRY, PAID, _load_registry(path)[PAID])


@pytest.mark.parametrize("name", SCENARIOS)
def test_a_decision_says_what_it_asks_and_its_limits(monkeypatch, paid_item, name):
    config, begin, expected = SCENARIOS[name]
    game = make(monkeypatch, **config)
    begin(game)
    for kind, owner, prompt, options, optional in expected:
        view = reach_decision(game)
        assert (view.kind, view.owner, view.prompt) == (kind, owner, prompt)
        assert (view.options, view.optional) == (options, optional)
        assert (view.min_choices, view.max_choices) == (0 if optional else 1, 1)
        commands = game.legal_commands(actor=owner)
        assert sum(isinstance(c, ChooseTarget) for c in commands) == options
        assert any(isinstance(c, DeclineDecision) for c in commands) is optional
        decline = "can be declined" if optional else "cannot be declined"
        row = f"Decision · choose 1 of {options} · {decline}\n  {prompt}"
        assert render_board(game.observe(owner)).endswith(row)
        for seat in set(game.state.turn_order) - {owner}:
            assert game.observe(seat).decision is None
            assert prompt not in render_board(game.observe(seat))
        offer(game, lambda c: isinstance(c, ChooseTarget))


def test_the_scenarios_cover_every_decision_kind():
    covered = {step[0] for _, _, steps in SCENARIOS.values() for step in steps}
    assert covered == set(DecisionKind)


def test_returning_monsters_can_stop_after_any_number(monkeypatch):
    """Mama Mega kills two monsters, and the event refills the second slot."""
    game = make(
        monkeypatch,
        items=[(A, MAMA_MEGA)],
        monsters=(FLY, FLY),
        refills=(CLOTTY, "WE_NEED_TO_GO_DEEPER"),
    )
    use(game)
    reach_decision(game)
    offer(game, lambda c: isinstance(c, ChooseTarget))
    seen = []
    while len(seen) < 2:
        decision = reach_decision(game)
        if decision.kind is DecisionKind.TRIGGER_ORDER:  # the event has two abilities
            offer(game, lambda c: isinstance(c, ChooseTarget))
            continue
        assert (decision.prompt, decision.min_choices) == (DEEPER, 0)
        seen.append(decision.options)
        if len(seen) == 1:
            chosen = offer(game, lambda c: isinstance(c, ChooseTarget)).target
    assert seen == [2, 1]
    offer(game, lambda c: isinstance(c, DeclineDecision))
    assert game.pending_decision is None
    assert any(card.card_id == FLY for card in game.zones.monster_discard.cards)
    places = [
        *game.zones.monster_deck.cards,
        *(m.card_ref for m in game.zones.monster_slots.slots if m is not None),
    ]
    assert chosen.card_ref in places


# ── A prompt for every production card ───────────────────────────────────────


def _production_choices():
    registries = (MONSTERS, _LOOT_REGISTRY, TREASURE_REGISTRY)
    for registry in registries:
        for card_id, card in registry.items():
            for ability in card.abilities:
                yield card_id, ability
    yield "curse entry", CURSE_ENTRY


def test_every_production_target_choice_states_its_purpose():
    card = ref("any", FLY)
    targets = {
        "chosen_player": PlayerTarget(A),
        "chosen_item": ItemTarget(A, card),
        "chosen_monster": MonsterTarget(0),
        "chosen_soul": SoulTarget(A, card),
        "chosen_deck": PileTarget("loot", "deck"),
    }
    checked = 0
    for card_id, ability in _production_choices():
        for selector in ability.targets:
            if isinstance(selector, ChoiceSelector):
                text = _selector_text(targets[selector.type], ability.effects)
                assert text not in _PLAIN.values(), (card_id, ability.ability_id)
                checked += 1
    assert checked >= 8


# ── Hidden information ───────────────────────────────────────────────────────


HIDDEN = {
    "incubus-swap": (_use("inspect_and_swap", PlayerTarget(B)), INCUBUS),
    "incubus-return": (_use("loot_and_return"), INCUBUS),
    "sack-head": (_use("sack_head_loot"), SACK_HEAD),
    "compass": (_end_turn, "THE_COMPASS"),
}


@pytest.mark.parametrize("name", HIDDEN)
def test_secret_cards_change_no_prompt_and_nothing_another_seat_sees(monkeypatch, name):
    """Two games differ only in the hands of A and B and in the loot deck."""
    begin, item = HIDDEN[name]
    seen = []
    for secret in (DIME, LOOT_COIN):
        game = make(
            monkeypatch,
            seats=(A, B, C),
            items=[(A, item)],
            hands=[(A, secret), (B, secret), (B, secret)],
            spare=secret,
        )
        begin(game)
        while True:
            decision = reach_decision(game)
            outsider = game.observe(C)
            hidden = replace(outsider, hand=())  # C's own draw is C's to see
            seen.append((decision, hidden, render_board(hidden)))
            assert outsider.decision is None
            assert pretty_name(secret) not in decision.prompt
            offer(game, lambda c: isinstance(c, ChooseTarget))
            if game.pending_decision is None:
                break
    half = len(seen) // 2
    assert half >= 1 and seen[:half] == seen[half:]


def test_observing_a_decision_changes_nothing(monkeypatch, paid_item):
    """Prompts are read, never stored: traces record the pending decision."""
    for config, begin, _ in SCENARIOS.values():
        game = make(monkeypatch, **config)
        begin(game)
        reach_decision(game)
        before = (
            asdict(game.pending_decision),
            game.rng._r.getstate(),
            tuple(game.log.events),
            game.stack.items(),
            game.zone_identities.active_bindings(),
        )
        for seat in game.state.turn_order:
            game.observe(seat)
        assert before == (
            asdict(game.pending_decision),
            game.rng._r.getstate(),
            tuple(game.log.events),
            game.stack.items(),
            game.zone_identities.active_bindings(),
        )
        assert "prompt" not in before[0]
