from __future__ import annotations

from typing import TYPE_CHECKING, List

from foursouls.cards.loot import (
    allows_monster_target,
    allows_roll_target,
    cancellation_scope,
    requires_target,
)
from foursouls.engine.dice import attack_roll_is_live
from foursouls.model.commands import (
    ActivateCharacterAbility,
    AttackMonster,
    AttackMonsterDeck,
    BuyShop,
    Command,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
    RollCombat,
)
from foursouls.model.phase import Phase
from foursouls.model.refs import CardRef
from foursouls.model.target import (
    MonsterTarget,
    PlayerTarget,
    RollTarget,
    StackItemTarget,
)
from foursouls.rulesets.common.items import item_activation_commands

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game

# Standard shop cost in cents (base game: one coin = 10 cents)
TREASURE_COST = 10


def legal_commands(game: Game) -> List[Command]:
    """
    Sprint 2 / Sprint 12 legality rules:
    - PassPriority: always legal.
    - EndTurn: legal only when phase is ACTION and the stack is empty.
    - PlayLoot(card_ref): one entry per card in the active player's hand when
        phase is ACTION, stack is empty, and loot quota not exhausted.
    - ActivateCharacterAbility: legal whenever the priority holder's character
        is untapped, regardless of phase or stack state (Sprint 12).
    """
    if game.game_over:
        return []

    state = game.state
    stack = game.stack

    holder_id = game.priority.current()
    is_active_holder = holder_id == state.active_player_id
    if game.pending_deck_attack is not None:
        return [
            PlaceRevealedMonster(slot_index=i)
            for i in range(game.zones.monster_slots.size)
        ]
    flags = state.turn_flags
    deck_available = (
        game.zones is not None
        and game.zones.draw_source("monster", game.rng).available()
    )
    forced_deck_attack = (
        flags.forced_deck_attacks > 0
        and deck_available
        and state.get_player(state.active_player_id).is_alive()
    )
    forced_slot = None
    if game.zones is not None and flags.forced_attack_slot is not None:
        target = game.zones.monster_slots.get(flags.forced_attack_slot)
        if (
            target is not None
            and target.card_ref == flags.forced_attack_card
            and (
                flags.forced_attack_entry_id is None
                or target.zone_entry_id == flags.forced_attack_entry_id
            )
            and not target.is_event
            and target.is_alive()
            and state.get_player(state.active_player_id).is_alive()
        ):
            forced_slot = flags.forced_attack_slot
    cmds: List[Command] = [PassPriority()]

    # EndTurn is legal in ACTION (normal) or END (after active-player death)
    if (
        is_active_holder
        and state.phase in (Phase.ACTION, Phase.END)
        and stack.empty()
        and not (
            state.phase == Phase.ACTION
            and (forced_deck_attack or forced_slot is not None)
        )
        and not (game.combat is not None and game.combat.from_deck)
    ):
        cmds.append(EndTurn())

    # ActivateCharacterAbility: legal for the priority holder whenever their
    # character is untapped — no phase or stack restriction (Sprint 12, R12.2).
    priority_holder = state.get_player(game.priority.current())
    char = priority_holder.character
    if char is not None and not char.is_tapped:
        cmds.append(ActivateCharacterAbility())

    rolls = game.pending_rolls()
    if state.phase == Phase.ACTION or rolls or not stack.empty():
        active = state.get_player(state.active_player_id)
        flags = state.turn_flags

        # PlayLoot and ActivateItem are instant-speed: legal whenever the
        # priority holder has priority during ACTION, stack state irrelevant.

        def _loot_play_cmds(ref: CardRef) -> list[PlayLoot]:
            """Return the legal plays of one specific loot card."""
            card_id = ref.card_id
            if card_id is None:
                return [PlayLoot(card_ref=ref)] if state.phase is Phase.ACTION else []
            if allows_roll_target(card_id):
                return [
                    PlayLoot(card_ref=ref, target=RollTarget(roll.stack_id))
                    for roll in rolls
                ]
            scope = cancellation_scope(card_id)
            if scope is None and state.phase is not Phase.ACTION:
                return []
            plays: list = []
            if not requires_target(card_id):
                plays.append(PlayLoot(card_ref=ref))
                return plays
            # Player targets
            if scope is None:
                for pid in state.turn_order:
                    plays.append(
                        PlayLoot(card_ref=ref, target=PlayerTarget(player_id=pid))
                    )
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

        # Active player's on-turn loot plays.
        if is_active_holder and flags.loot_plays_used < flags.loot_plays_allowed:
            for card_ref in active.hand:
                cmds.extend(_loot_play_cmds(card_ref))

        # Off-turn loot plays granted to the priority holder (e.g. opponent
        # tapped their character on this player's turn).
        if holder_id != state.active_player_id:
            holder_extra = flags.extra_loot_plays.get(str(holder_id), 0)
            if holder_extra > 0:
                holder = state.get_player(holder_id)
                for card_ref in holder.hand:
                    cmds.extend(_loot_play_cmds(card_ref))

        cmds.extend(item_activation_commands(game, rolls))

        # The remaining actions require a clear stack.
        if is_active_holder and state.phase is Phase.ACTION and stack.empty():
            if not flags.purchase_used and game.zones is not None:
                for idx in game.zones.shop_slots.filled_indices():
                    if active.cents >= TREASURE_COST:
                        cmds.append(BuyShop(slot_index=idx))

            # AttackMonster: one entry per occupied non-event monster slot.
            # Also requires: attack not yet used this turn, no combat already active,
            # and the monster must be alive (0 HP monsters die automatically before
            # any player receives priority — they should never be attack targets).
            if forced_slot is not None and game.combat is None:
                cmds.append(AttackMonster(slot_index=forced_slot))
            elif (
                not forced_deck_attack
                and not flags.attack_used
                and game.zones is not None
                and game.combat is None
            ):
                for idx in game.zones.monster_slots.filled_indices():
                    monster = game.zones.monster_slots.get(idx)
                    if (
                        monster is not None
                        and not monster.is_event
                        and monster.is_alive()
                    ):
                        cmds.append(AttackMonster(slot_index=idx))

            if (
                (forced_slot is None or forced_deck_attack)
                and deck_available
                and game.combat is None
                and active.is_alive()
                and (
                    not flags.attack_used
                    or flags.forced_deck_attacks
                    or flags.optional_deck_attacks
                )
            ):
                cmds.append(AttackMonsterDeck())

            # RollCombat: legal only while combat is active.
            if game.combat is not None and attack_roll_is_live(game, game.combat):
                cmds.append(RollCombat())

    return cmds
