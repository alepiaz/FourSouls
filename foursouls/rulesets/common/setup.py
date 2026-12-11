from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Optional, cast

from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY, get_bonus_soul_def
from foursouls.cards.characters import get_character_def
from foursouls.cards.monsters import get_monster_def
from foursouls.cards.validation import (
    CardCategory,
    validate_card_id,
    validate_card_ref,
    validate_item_ref,
)
from foursouls.engine.bonus_souls import BonusSoulZone, validate_bonus_soul_supply
from foursouls.engine.conservation import PhysicalCardManifest, player_locations
from foursouls.engine.events import GameSetupCompleted
from foursouls.engine.game_loop import Game
from foursouls.engine.game_zones import GameZones
from foursouls.engine.rng import RNG
from foursouls.engine.zones import DeckZone, DiscardZone, SlotsZone
from foursouls.model.game_state import GameState
from foursouls.model.item_in_play import ItemInPlay
from foursouls.model.monster_in_play import MonsterInPlay
from foursouls.model.piles import DeckKind
from foursouls.model.refs import CardRef, InstanceId, PlayerId
from foursouls.rulesets.common.bonus_souls import (
    bonus_soul_metrics,
    claim_bonus_souls_for_seats,
)
from foursouls.rulesets.common.combat import place_monster_card


def _validate_setup_cards(
    state: GameState,
    loot_cards: Sequence[CardRef],
    treasure_cards: Sequence[CardRef],
    monster_cards: Sequence[CardRef],
    *,
    allow_synthetic_cards: bool,
) -> None:
    """Preflight every supplied deck/ref before RNG or game-state mutation."""
    for refs, category in (
        (loot_cards, "loot"),
        (treasure_cards, "treasure"),
        (monster_cards, "monster"),
    ):
        for index, ref in enumerate(refs):
            validate_card_ref(
                ref,
                cast(CardCategory, category),
                location=f"{category}_deck[{index}]",
                allow_synthetic_cards=allow_synthetic_cards,
            )
    for player_id in state.turn_order:
        player = state.get_player(player_id)
        for ref in player.curses:
            if not get_monster_def(ref.card_id).is_curse:
                raise ValueError(f"{ref.card_id} is not a curse")
        if player.character is not None:
            char_ref = player.character.card_ref
            validate_card_ref(
                char_ref,
                "character",
                location=f"{player_id}.character",
                allow_synthetic_cards=allow_synthetic_cards,
            )
            character = get_character_def(
                char_ref.card_id,
                allow_synthetic_cards=allow_synthetic_cards,
            )
            if character.starting_eternal is not None:
                # A real character's configured starting item must be real,
                # even in a fixture with otherwise synthetic cards.
                validate_card_id(
                    character.starting_eternal,
                    "treasure",
                    location=f"{player_id}.starting_eternal ({char_ref.card_id})",
                )
        for index, ref in enumerate(player.hand):
            validate_card_ref(
                ref,
                "loot",
                location=f"{player_id}.hand[{index}]",
                allow_synthetic_cards=allow_synthetic_cards,
            )
        for index, item in enumerate(player.items):
            validate_item_ref(
                item.card_ref,
                location=f"{player_id}.items[{index}]",
                allow_synthetic_cards=allow_synthetic_cards,
            )


def _planned_starting_eternals(state: GameState, *, allow_synthetic_cards: bool):
    """Derive generated physical refs from character definitions, before dealing."""
    for index, player_id in enumerate(state.turn_order):
        char = state.get_player(player_id).character
        if char is None or char.card_ref.card_id is None:
            continue
        definition = get_character_def(
            char.card_ref.card_id,
            allow_synthetic_cards=allow_synthetic_cards,
        )
        if definition.starting_eternal is not None:
            yield (
                player_id,
                CardRef(InstanceId(f"eternal-{index}"), definition.starting_eternal),
            )


def _setup_manifest(
    state, loot_cards, treasure_cards, monster_cards, bonus_soul_cards=()
):
    locations = list(player_locations(state))
    for name, cards in (
        ("loot_deck", loot_cards),
        ("treasure_deck", treasure_cards),
        ("monster_deck", monster_cards),
        ("bonus_souls", bonus_soul_cards),
    ):
        locations.extend((f"{name}[{index}]", ref) for index, ref in enumerate(cards))
    locations.extend(
        (f"{pid}.generated_eternal", ref)
        for pid, ref in _planned_starting_eternals(state, allow_synthetic_cards=False)
    )
    return PhysicalCardManifest.from_locations(locations)


def _assign_starting_eternals(game: Game) -> None:
    """
    For each player whose character has a `starting_eternal` CardId defined,
    create an ItemInPlay (eternal=True, recharge_on from TreasureDef) and add it
    to their items. Fire on_enters_play immediately.
    """
    from foursouls.cards.treasures import TREASURE_REGISTRY
    from foursouls.rulesets.common.items import fire_on_enters_play

    for player_id, ref in _planned_starting_eternals(
        game.state,
        allow_synthetic_cards=game.allow_synthetic_cards,
    ):
        player = game.state.get_player(player_id)
        defn = TREASURE_REGISTRY[ref.card_id]
        item = ItemInPlay(card_ref=ref, eternal=True, recharge_on=defn.recharge_on)
        item.counters.update(defn.starting_counters)

        player.items.append(item)
        fire_on_enters_play(game, player_id, item)


def _make_deck(
    cards: Sequence[CardRef],
) -> tuple[DeckZone[CardRef], DiscardZone[CardRef]]:
    return DeckZone(cards=list(cards)), DiscardZone()


def _deck_origins(
    state: GameState, loot, treasure, monster
) -> dict[InstanceId, DeckKind]:
    from foursouls.cards.loot import is_trinket

    groups: tuple[tuple[DeckKind, Sequence[CardRef]], ...] = (
        ("loot", loot),
        ("treasure", treasure),
        ("monster", monster),
    )
    origins: dict[InstanceId, DeckKind] = {
        card.instance_id: kind for kind, cards in groups for card in cards
    }
    for player in state.players.values():
        for ref in player.hand:
            origins.setdefault(ref.instance_id, "loot")
        for item in player.items:
            origins.setdefault(
                item.card_ref.instance_id,
                "loot" if is_trinket(item.card_ref.card_id) else "treasure",
            )
        for ref in (*player.souls, *player.curses):
            origins.setdefault(ref.instance_id, "monster")
    return origins


def _validate_initial_bonus_claims(
    state: GameState,
    cards: Sequence[CardRef],
    loot_count: int,
    starting_hand_size: int,
) -> None:
    """Reject contested custom starting states before dealing or consuming RNG."""
    if not cards:
        return
    metrics = []
    for seat in state.turn_order:
        snapshot = bonus_soul_metrics(state.get_player(seat))
        drawn = min(loot_count, max(0, starting_hand_size))
        loot_count -= drawn
        metrics.append(replace(snapshot, hand_size=snapshot.hand_size + drawn))
    for ref in cards:
        definition = get_bonus_soul_def(ref.card_id)
        eligible = sum(
            getattr(m, definition.metric) >= definition.threshold for m in metrics
        )
        if eligible > 1:
            raise ValueError("Contested bonus soul in custom starting state")


def _prepare_setup_manifest(
    state,
    loot_cards,
    treasure_cards,
    monster_cards,
    bonus_soul_cards,
    *,
    starting_hand_size,
    allow_synthetic_cards,
    check_conservation,
):
    validate_bonus_soul_supply(bonus_soul_cards)
    _validate_initial_bonus_claims(
        state, bonus_soul_cards, len(loot_cards), starting_hand_size
    )
    if any(
        ref.card_id in BONUS_SOUL_REGISTRY
        for player in state.players.values()
        for ref in player.souls
    ):
        raise ValueError("Setup cannot start with a claimed bonus soul")
    if (check_conservation or bonus_soul_cards) and allow_synthetic_cards:
        raise ValueError("physical conservation requires a real card profile")
    # With bonus souls, preflight their physical IDs even when boundary checks
    # are disabled. Keep the existing default path unchanged.
    return (
        _setup_manifest(
            state, loot_cards, treasure_cards, monster_cards, bonus_soul_cards
        )
        if check_conservation or bonus_soul_cards
        else None
    )


def setup_game(
    state: GameState,
    *,
    loot_cards: Sequence[CardRef],
    treasure_cards: Sequence[CardRef],
    monster_cards: Sequence[CardRef],
    rng: RNG,
    starting_hand_size: int = 3,
    shop_size: int = 2,
    monster_slot_count: int = 2,
    starter_id: Optional[PlayerId] = None,
    allow_synthetic_cards: bool = False,
    check_conservation: bool = False,
    bonus_soul_cards: Sequence[CardRef] = (),
) -> Game:
    """
    Shuffle decks, deal starting hands, fill shop and monster slots.
    Returns a fully initialised Game (zones live on Game).
    Synthetic cards require explicit opt-in for isolated test fixtures.
    """
    _validate_setup_cards(
        state,
        loot_cards,
        treasure_cards,
        monster_cards,
        allow_synthetic_cards=allow_synthetic_cards,
    )
    manifest = _prepare_setup_manifest(
        state,
        loot_cards,
        treasure_cards,
        monster_cards,
        bonus_soul_cards,
        starting_hand_size=starting_hand_size,
        allow_synthetic_cards=allow_synthetic_cards,
        check_conservation=check_conservation,
    )
    loot_deck, loot_discard = _make_deck(loot_cards)
    treasure_deck, treasure_discard = _make_deck(treasure_cards)
    monster_deck, monster_discard = _make_deck(monster_cards)

    loot_deck.shuffle(rng)
    treasure_deck.shuffle(rng)
    monster_deck.shuffle(rng)

    # Deal starting loot hands, guarded against short decks
    for player_id in state.turn_order:
        player = state.get_player(player_id)
        for _ in range(starting_hand_size):
            if loot_deck.empty():
                break
            player.hand.extend(loot_deck.draw(1))

    # Fill shop slots from treasure deck
    shop_slots: SlotsZone[CardRef] = SlotsZone(size=shop_size)
    for idx in range(shop_size):
        if not treasure_deck.empty():
            shop_slots.set(idx, treasure_deck.draw(1)[0])

    # Resolve starting player: explicit starter_id takes priority, else keep existing
    if starter_id is not None:
        state.active_player_id = starter_id

    m_slots: SlotsZone[MonsterInPlay] = SlotsZone(size=monster_slot_count)

    zones = GameZones(
        loot_deck=loot_deck,
        loot_discard=loot_discard,
        treasure_deck=treasure_deck,
        treasure_discard=treasure_discard,
        monster_deck=monster_deck,
        monster_discard=monster_discard,
        shop_slots=shop_slots,
        monster_slots=m_slots,
        origins=_deck_origins(state, loot_cards, treasure_cards, monster_cards),
        bonus_souls=BonusSoulZone.from_supply(bonus_soul_cards, rng),
    )

    game = Game(
        state=state,
        zones=zones,
        rng=rng,
        allow_synthetic_cards=allow_synthetic_cards,
        physical_manifest=manifest if check_conservation else None,
    )

    initial_claims = claim_bonus_souls_for_seats(game, state.turn_order)
    for player in state.players.values():
        if player.character is not None:
            player.character.tap()
    _assign_starting_eternals(game)

    _fill_initial_monster_slots(game, monster_slot_count)

    game.setup_completion = GameSetupCompleted(
        player_ids=tuple(state.turn_order),
        starting_hand_size=starting_hand_size,
        shop_size=shop_size,
        monster_slot_count=monster_slot_count,
    )
    game.resolve_setup_triggers()
    if initial_claims:
        game.check_soul_victory()

    game.assert_card_conservation()
    return game


def _fill_initial_monster_slots(game: Game, monster_slot_count: int) -> None:
    # Setup skips events, inspecting each original card at most once.
    zones = game.zones
    if zones is None:
        raise RuntimeError("setup requires game zones")
    deck = zones.monster_deck
    slot_index = 0
    for _ in range(len(deck)):
        if slot_index == monster_slot_count:
            break
        ref = deck.draw(1)[0]
        definition = get_monster_def(
            ref.card_id, allow_synthetic_cards=game.allow_synthetic_cards
        )
        if definition.is_event:
            deck.put_on_bottom(ref)
        else:
            place_monster_card(game, slot_index, ref)
            slot_index += 1
