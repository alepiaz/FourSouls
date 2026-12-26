from __future__ import annotations

from typing import TYPE_CHECKING, List

from foursouls.cards.loot import (
    allows_monster_target,
    allows_roll_target,
    cancellation_scope,
    requires_target,
)
from foursouls.engine.controlled_effects import (
    TREASURE_COST as TREASURE_COST,
)
from foursouls.engine.controlled_effects import (
    attack_modifier,
    purchase_limit,
    shop_cost,
)
from foursouls.engine.monster_stats import can_attack_monster
from foursouls.model.commands import (
    ActivateCharacterAbility,
    AttackMonster,
    AttackMonsterDeck,
    BuyShop,
    BuyTreasureDeck,
    Command,
    DeclareAttack,
    DeclarePurchase,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.phase import Phase
from foursouls.model.refs import CardRef
from foursouls.model.target import (
    PlayerTarget,
    RollTarget,
    StackItemTarget,
)
from foursouls.rulesets.common.items import item_activation_commands
from foursouls.rulesets.common.loot import ordinary_loot_play_available

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game


def _forced_attack_slot(game: Game) -> int | None:
    state = game.state
    flags = state.turn_flags
    attacker = state.get_player(state.active_player_id)
    if game.zones is not None and flags.forced_attack_slot is not None:
        target = game.zones.monster_slots.get(flags.forced_attack_slot)
        if (
            target is not None
            and target.card_ref == flags.forced_attack_card
            and (
                flags.forced_attack_entry_id is None
                or target.zone_entry_id == flags.forced_attack_entry_id
            )
            and can_attack_monster(attacker, target)
        ):
            return flags.forced_attack_slot
    return None


def _face_up_attack_targets(game: Game) -> list[Command]:
    if game.zones is None:
        return []
    attacker = game.state.get_player(game.state.active_player_id)
    slots = game.zones.monster_slots
    targets: list[Command] = []
    for index in slots.filled_indices():
        monster = slots.get(index)
        if monster is not None and can_attack_monster(attacker, monster):
            targets.append(AttackMonster(slot_index=index))
    return targets


def _deck_attack_available(game: Game) -> bool:
    return (
        game.zones is not None
        and game.zones.draw_source("monster", game.rng).available()
    )


def attack_targets(game: Game) -> tuple[list[Command], bool]:
    """Return current attack target commands and whether an attack is required."""
    state = game.state
    flags = state.turn_flags
    deck_available = _deck_attack_available(game)
    forced_deck_attack = flags.forced_deck_attacks > 0 and deck_available
    forced_slot = _forced_attack_slot(game)
    active = state.get_player(state.active_player_id)
    targets: list[Command] = []
    required = forced_deck_attack or forced_slot is not None
    if not active.is_alive():
        return targets, False
    if game.combat is not None:
        return targets, required
    if forced_slot is not None:
        targets.append(AttackMonster(slot_index=forced_slot))
    elif not forced_deck_attack and _ordinary_attack_available(game):
        targets.extend(_face_up_attack_targets(game))

    if _can_attack_deck(game, deck_available, forced_deck_attack, forced_slot):
        targets.append(AttackMonsterDeck())
    return targets, required


def _can_attack_deck(
    game: Game, available: bool, forced: bool, forced_slot: int | None
) -> bool:
    flags = game.state.turn_flags
    allowance = _ordinary_attack_available(game) or bool(flags.optional_deck_attacks)
    return forced or (forced_slot is None and available and allowance)


def _ordinary_attack_available(game: Game) -> bool:
    state = game.state
    flags = state.turn_flags
    active = state.get_player(state.active_player_id)
    return flags.additional_attacks > 0 or flags.attacks_used < 1 + attack_modifier(
        active
    )


def _purchase_prices(game: Game) -> list[tuple[Command, int]]:
    """Return everything for sale with its price now."""
    if game.zones is None:
        return []
    in_shop = shop_cost(game.state.get_player(game.state.active_player_id))
    prices: list[tuple[Command, int]] = [
        (BuyShop(index), in_shop) for index in game.zones.shop_slots.filled_indices()
    ]
    if game.zones.draw_source("treasure", game.rng).available():
        prices.append((BuyTreasureDeck(), TREASURE_COST))
    return prices


def purchase_choices(game: Game) -> list[Command]:
    """Return what the active player can pay now, which is all a purchase offers."""
    cents = game.state.get_player(game.state.active_player_id).cents
    return [command for command, price in _purchase_prices(game) if price <= cents]


def cheapest_purchase(game: Game) -> int | None:
    """Return the lowest price, or None if nothing is for sale."""
    return min((price for _, price in _purchase_prices(game)), default=None)


def legal_commands(game: Game) -> List[Command]:
    """Offer actions for the current rules window and its entitled seat."""
    if game.game_over:
        return []

    state = game.state
    is_active_holder = game.priority.current() == state.active_player_id
    if game.pending_deck_attack is not None:
        return [
            PlaceRevealedMonster(slot_index=i)
            for i in range(game.zones.monster_slots.size)
        ]
    idle_action = (
        is_active_holder
        and state.phase is Phase.ACTION
        and game.stack.empty()
        and game.combat is None
        and not game.end_declared
        and not game.attack_declared
        and not game.purchase_declared
    )
    cmds: List[Command] = [PassPriority()]
    if idle_action:
        if game.purchase_choice_pending:
            return purchase_choices(game)
        targets, required = attack_targets(game)
        if game.attack_target_pending and targets:
            return targets
        if not required:
            cmds.append(EndTurn())
        if targets:
            cmds.append(DeclareAttack())
        active = state.get_player(state.active_player_id)
        # Cents can still arrive in response, so being short does not matter yet.
        if (
            state.turn_flags.purchases_used < purchase_limit(active)
            and cheapest_purchase(game) is not None
        ):
            cmds.append(DeclarePurchase())

    character = state.get_player(game.priority.current()).character
    if character is not None and not character.is_tapped:
        cmds.append(ActivateCharacterAbility())
    cmds.extend(_response_commands(game))
    return cmds


def _response_commands(game: Game) -> list[Command]:
    state = game.state
    flags = state.turn_flags
    holder_id = game.priority.current()
    is_active_holder = holder_id == state.active_player_id
    cmds: list[Command] = []
    rolls = game.pending_rolls()

    def _loot_play_cmds(ref: CardRef) -> list[PlayLoot]:
        """Return the legal plays of one specific loot card."""
        card_id = ref.card_id
        if card_id is None:
            return [PlayLoot(card_ref=ref)]
        if allows_roll_target(card_id):
            return [
                PlayLoot(card_ref=ref, target=RollTarget(roll.stack_id))
                for roll in rolls
            ]
        scope = cancellation_scope(card_id)
        plays: list = []
        if not requires_target(card_id):
            plays.append(PlayLoot(card_ref=ref))
            return plays
        # Player targets
        if scope is None:
            plays.extend(PlayLoot(ref, PlayerTarget(pid)) for pid in state.turn_order)
        # Monster targets
        if allows_monster_target(card_id) and game.zones is not None:
            for idx in game.zones.monster_slots.filled_indices():
                monster = game.zones.monster_slots.get(idx)
                if monster is not None and not monster.is_event:
                    plays.append(
                        PlayLoot(card_ref=ref, target=game.monster_target(idx))
                    )
        # Stack item targets (Butter Bean)
        if scope is not None:
            plays.extend(
                PlayLoot(card_ref=ref, target=StackItemTarget(item.stack_id))
                for item in game.stack.cancellable(scope)
            )
        return plays

    if flags.extra_loot_plays.get(str(holder_id), 0) > 0 or (
        is_active_holder and ordinary_loot_play_available(game)
    ):
        for card_ref in state.get_player(holder_id).hand:
            cmds.extend(_loot_play_cmds(card_ref))

    cmds.extend(item_activation_commands(game, rolls))

    return cmds
