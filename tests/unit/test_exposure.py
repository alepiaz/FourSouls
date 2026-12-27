"""Card counts follow the protocol, add up, and leave the games as they are."""

import json
from collections import Counter

import pytest

from agents.registry import POLICIES
from foursouls import batch
from foursouls.batch import BatchConfig, main, merge, run_batch
from foursouls.cards.loot import LOOT_COIN, SOUL_HEART
from foursouls.cards.monsters import CLOTTY, CURSED_CHEST
from foursouls.cards.treasures import DRY_BABY, MAMA_MEGA, MEAT_BANG
from foursouls.engine.rng import RNG
from foursouls.exposure import Exposure
from foursouls.model.commands import (
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    BuyShop,
    BuyTreasureDeck,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.game_state import GameState
from foursouls.model.player_state import PlayerState
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.profiles import MIXED_EDITION_DEMO_3C
from foursouls.rulesets.common.setup import setup_game
from tests.roll_support import (
    choose_attack,
    choose_purchase,
    complete_turn,
    pass_cycle,
    reach_action,
)

A, B = PlayerId("A"), PlayerId("B")
DECOY, CURVED_HORN = CardId("DECOY"), CardId("CURVED_HORN")
CONFIG = BatchConfig(0, ("scoring", "scoring"), MIXED_EDITION_DEMO_3C.profile_id)


@pytest.fixture(autouse=True)
def known_revision(monkeypatch):
    monkeypatch.setenv("GITHUB_SHA", "a-revision")


def ref(name, card):
    return CardRef(InstanceId(name), card)


class Watched:
    """A small game whose every public command goes through a recorder."""

    def __init__(
        self,
        *,
        hand=(),
        items=(),
        rival_items=(),
        treasures=(),
        monsters=(CLOTTY,) * 3,
    ):
        a, b = PlayerState(A, 4, 4, cents=30), PlayerState(B, 4, 4)
        a.hand.extend(ref(f"hand-{n}", card) for n, card in enumerate(hand))
        for name, player, cards in (("a", a, items), ("b", b, rival_items)):
            for n, card in enumerate(cards):
                player.gain_treasure(ref(f"{name}-{n}", card))
        self.game = setup_game(
            GameState.from_players([a, b]),
            loot_cards=[ref(f"loot-{n}", LOOT_COIN) for n in range(12)],
            treasure_cards=[ref(f"treasure-{n}", c) for n, c in enumerate(treasures)],
            monster_cards=[ref(f"monster-{n}", c) for n, c in enumerate(monsters)],
            rng=RNG(seed=0),
            starting_hand_size=0,
            monster_slot_count=1,
            shop_size=1,
            check_conservation=True,
        )
        self.recorder = Exposure(MIXED_EDITION_DEMO_3C)
        self.recorder.start(self.game)

    def __getattr__(self, name):
        return getattr(self.game, name)

    def step(self, command, *, actor=None):
        self.recorder.before(self.game, self.game.legal_commands(), command)
        result = self.game.step(command, actor=actor)
        self.recorder.after(self.game, result.events)
        return result

    def count(self, card, *fields):
        counts = self.recorder.cards()[card]
        return tuple(counts[field] for field in fields)

    def offers(self, card, action):
        """Return the offers by choice, by turn and by stay."""
        units = ("choices", "turns", "stays")
        return self.count(card, *(f"{action}_offered_{unit}" for unit in units))


# ── Loot: offers, stays and uses ────────────────────────────────────────────


def test_offers_count_by_choice_by_turn_and_by_stay():
    game = Watched(hand=[SOUL_HEART])
    reach_action(game)
    assert game.offers(SOUL_HEART, "play") == (0, 0, 0)  # no loot play until now
    choose_attack(game, AttackMonster(0))
    # A could play it when declaring and when passing, not when choosing the target.
    assert game.offers(SOUL_HEART, "play") == (2, 1, 1)
    assert game.count(SOUL_HEART, "played") == (0,)


def test_a_card_kept_for_two_turns_is_one_stay():
    game = Watched(hand=[SOUL_HEART])
    for _ in range(3):  # A, then B, then A again
        reach_action(game)
        complete_turn(game)
    assert game.offers(SOUL_HEART, "play")[1:] == (2, 1)
    assert game.count(SOUL_HEART, "obtained", "starting") == (1, 1)


def test_the_targets_of_one_card_are_one_offer_and_two_copies_are_two():
    game = Watched(hand=[SOUL_HEART, SOUL_HEART])
    reach_action(game)
    plays = [c for c in game.legal_commands() if getattr(c, "target", None)]
    assert len(plays) > 2  # each copy can protect a player or the monster
    game.step(plays[0], actor=A)
    assert game.offers(SOUL_HEART, "play") == (2, 2, 2)
    assert game.count(SOUL_HEART, "played") == (1,)


def test_a_trinket_is_obtained_once_although_it_enters_play():
    game = Watched(hand=[CURVED_HORN])
    reach_action(game)
    game.step(PlayLoot(ref("hand-0", CURVED_HORN)), actor=A)
    pass_cycle(game)
    assert [item.card_ref.card_id for item in game.state.get_player(A).items] == [
        CURVED_HORN
    ]
    assert game.count(CURVED_HORN, "obtained", "starting", "played") == (1, 1, 1)


# ── Treasures: purchases and activations ────────────────────────────────────


def test_a_card_in_the_shop_is_offered_only_when_it_can_be_bought():
    game = Watched(treasures=[MEAT_BANG, MEAT_BANG])
    reach_action(game)
    assert game.offers(MEAT_BANG, "buy") == (0, 0, 0)
    choose_purchase(game, BuyShop(0))
    assert game.offers(MEAT_BANG, "buy") == (1, 1, 1)
    bought = game.count(MEAT_BANG, "bought_from_shop", "bought_from_deck", "obtained")
    assert bought == (1, 0, 1)


def test_a_card_bought_unseen_is_obtained_and_not_offered():
    game = Watched(treasures=[DRY_BABY, MAMA_MEGA])
    shop, top = game.zones.shop_slots.get(0), game.zones.treasure_deck.peek()
    reach_action(game)
    choose_purchase(game, BuyTreasureDeck())
    assert game.offers(top.card_id, "buy") == (0, 0, 0)
    bought = ("bought_from_shop", "bought_from_deck", "obtained", "starting")
    assert game.count(top.card_id, *bought) == (0, 1, 1, 0)
    assert game.offers(shop.card_id, "buy") == (1, 1, 1)
    assert game.count(shop.card_id, *bought) == (0, 0, 0, 0)


def test_an_exchange_obtains_both_items_and_starts_new_stays():
    game = Watched(items=[DECOY], rival_items=[MAMA_MEGA])
    reach_action(game)
    assert game.offers(MAMA_MEGA, "activate")[2] == 1  # B could respond
    swap = next(c for c in game.legal_commands() if isinstance(c, ActivateItem))
    game.step(swap, actor=A)
    pass_cycle(game)
    assert game.count(DECOY, "obtained", "starting", "activated") == (2, 1, 1)
    assert game.count(MAMA_MEGA, "obtained", "starting", "activated") == (2, 1, 0)
    game.step(PassPriority(), actor=A)  # A could use it now
    # Two stays, but one physical card offered in one turn.
    assert game.state.turn_number == 1
    assert game.offers(MAMA_MEGA, "activate")[1:] == (1, 2)


def test_a_passive_treasure_has_no_use_to_count():
    cards = Exposure(MIXED_EDITION_DEMO_3C).cards()
    assert cards[DRY_BABY]["type"] == cards[MEAT_BANG]["type"] == "passive_treasure"
    assert "activated" not in cards[DRY_BABY]
    assert cards[MAMA_MEGA]["activated"] == 0
    assert cards[CURSED_CHEST] == {"type": "event", "entered": 0}


def test_a_monster_that_comes_back_from_under_an_event_starts_a_new_stay():
    game = Watched(monsters=[CLOTTY, CURSED_CHEST])
    reach_action(game)
    choose_attack(game, AttackMonsterDeck())
    assert game.offers(CLOTTY, "attack") == (1, 1, 1)
    game.step(PlaceRevealedMonster(0), actor=A)
    while not game.stack.empty():
        pass_cycle(game)
    assert game.count(CURSED_CHEST, "entered") == (1,)
    assert game.count(CLOTTY, "entered", "attacked_from_deck") == (2, 0)
    complete_turn(game)
    reach_action(game)
    choose_attack(game, AttackMonster(0))
    assert game.offers(CLOTTY, "attack") == (2, 2, 2)
    assert game.count(CLOTTY, "attacked_in_slot") == (1,)


# ── Whole games ─────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    """Two games of the reference batch, with their trace and their counts."""
    output = tmp_path_factory.mktemp("exposure") / "batch"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("GITHUB_SHA", "a-revision")
        manifest = run_batch(CONFIG, 2, output, traces=[0, 1], exposure=True)
    return output, manifest


def _cards(directory):
    return json.loads((directory / batch.EXPOSURE).read_text("utf-8"))["cards"]


def _total(cards, field):
    return sum(card.get(field, 0) for card in cards.values())


def test_counts_by_card_add_up_to_the_commands_of_each_kind(played):
    output, manifest = played
    cards, kinds = _cards(output), manifest["totals"]["command_counts"]
    for field, kind in {
        "played": "PLAY_LOOT",
        "activated": "ACTIVATE_ITEM",
        "bought_from_shop": "BUY_SHOP",
        "bought_from_deck": "BUY_TREASURE_DECK",
        "attacked_in_slot": "ATTACK_MONSTER",
    }.items():
        assert _total(cards, field) == kinds[kind] > 0


def test_counts_agree_with_the_saved_traces(played):
    output, _ = played
    seen = Counter()
    for index in (0, 1):
        trace = json.loads((output / f"game-{index}.json").read_text("utf-8"))["trace"]
        events = list(trace[0]["setup"])
        for entry in trace[1:]:
            events += entry["events"]
            if entry["command"]["kind"] == "PLAY_LOOT":
                seen["played", entry["command"]["card_ref"]["card_id"]] += 1
        for event in events:
            card = (event.get("card_ref") or {}).get("card_id")
            if event["name"] in ("CardDrawn", "ShopBought"):
                seen["obtained", card] += 1
            elif event["name"] in ("MonsterEnteredActiveSlot", "EventEntered"):
                seen["entered", card] += 1
            elif event["name"] == "MonsterDied":
                seen["defeated", card] += 1
            elif event["name"] == "CombatEntered":
                seen["attacked", event["monster_id"]] += 1
    for card_id, card in _cards(output).items():
        new = card.get("obtained", 0) - card.get("starting", 0)
        attacked = card.get("attacked_in_slot", 0) + card.get("attacked_from_deck", 0)
        assert new == seen["obtained", card_id], card_id
        assert attacked == seen["attacked", card_id], card_id
        for field in ("played", "entered", "defeated"):
            assert card.get(field, 0) == seen[field, card_id], card_id


def test_recording_changes_no_file_and_a_second_run_gives_the_same_counts(
    played, tmp_path
):
    output, manifest = played
    assert run_batch(CONFIG, 2, tmp_path / "plain", traces=[0, 1]) == manifest
    assert not (tmp_path / "plain" / batch.EXPOSURE).exists()
    for name in (batch.GAMES, batch.MANIFEST, "game-0.json", "game-1.json"):
        assert (tmp_path / "plain" / name).read_bytes() == (output / name).read_bytes()
    shards = [tmp_path / "first", tmp_path / "second"]
    for start, shard in enumerate(shards):
        run_batch(CONFIG, 1, shard, start=start, exposure=True)
    assert merge(shards, tmp_path / "joined") == manifest
    joined = (tmp_path / "joined" / batch.EXPOSURE).read_bytes()
    assert joined == (output / batch.EXPOSURE).read_bytes()


def test_a_refused_choice_is_not_counted(tmp_path, monkeypatch):
    monkeypatch.setitem(POLICIES, "broken", lambda _rng: lambda _view: AttackMonster(9))
    config = BatchConfig(0, ("broken", "broken"), CONFIG.profile_id)
    assert run_batch(config, 1, tmp_path, exposure=True)["totals"]["errors"] == 1
    cards = _cards(tmp_path)
    assert _total(cards, "play_offered_choices") == _total(cards, "attacked_in_slot")
    assert _total(cards, "starting") == 8  # two hands of three and two starting items


# ── Files ───────────────────────────────────────────────────────────────────


def _main(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["batch", *map(str, args)])
    return main()


def test_cli_writes_and_joins_the_counts_on_request(tmp_path, monkeypatch):
    shards = [tmp_path / "a", tmp_path / "b"]
    for start, shard in enumerate(shards):
        options = ["--games", 1, "--start", start, "--cap", 20, "--exposure"]
        assert _main(monkeypatch, "run", shard, *options) == 0
    assert _main(monkeypatch, "merge", tmp_path / "joined", *shards) == 0
    record = json.loads((tmp_path / "joined" / batch.EXPOSURE).read_text("utf-8"))
    manifest = json.loads((tmp_path / "joined" / batch.MANIFEST).read_text("utf-8"))
    for key in ("start", "games", "games_sha256"):
        assert record[key] == manifest[key]
    parts = [_total(_cards(shard), "starting") for shard in shards]
    assert _total(record["cards"], "starting") == sum(parts) == 16


def test_merge_refuses_counts_that_are_missing_or_of_other_games(tmp_path):
    config = BatchConfig(7, ("combat", "combat"), cap=20)
    shards = [tmp_path / "a", tmp_path / "b"]
    for start, shard in enumerate(shards):
        run_batch(config, 1, shard, start=start, exposure=start == 0)
    with pytest.raises(ValueError, match="no exposure.json, but another shard has it"):
        merge(shards, tmp_path / "joined")
    counts = shards[1] / batch.EXPOSURE
    counts.write_bytes((shards[0] / batch.EXPOSURE).read_bytes())
    with pytest.raises(ValueError, match="card counts of other games"):
        merge(shards, tmp_path / "joined")
    counts.write_text('{"version": 0}', encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported exposure version"):
        merge(shards, tmp_path / "joined")
    assert not (tmp_path / "joined").exists()
