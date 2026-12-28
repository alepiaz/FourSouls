from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from foursouls.cards.bonus_souls import BONUS_SOUL_REGISTRY
from foursouls.engine.events import ItemGiven, PileTopMoved
from foursouls.engine.target_resolver import TargetResolver
from foursouls.model.piles import PileDestination
from foursouls.model.target import (
    AnyTarget,
    ItemTarget,
    MonsterTarget,
    PileTarget,
    PlayerTarget,
    SoulTarget,
)
from foursouls.rulesets.common.bonus_souls import retire_removed_bonus_soul

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.model.game_state import GameState
    from foursouls.model.refs import PlayerId


@dataclass(frozen=True, slots=True)
class MoveCardEffect:
    game: Game
    target: AnyTarget
    destination: PileDestination

    def validate(self, ctx: GameState) -> bool:
        target = self.target
        if self.game.zones is None or not isinstance(
            target, (ItemTarget, SoulTarget, MonsterTarget)
        ):
            return False
        if isinstance(target, MonsterTarget) and (
            target.card_ref is None
            or not 0 <= target.slot_index < len(self.game.zones.monster_slots)
        ):
            return False
        return self._validate_destination(target)

    def _validate_destination(
        self, target: ItemTarget | SoulTarget | MonsterTarget
    ) -> bool:
        zones = self.game.zones
        if zones is None or target.card_ref is None:
            return False
        resolver = TargetResolver(self.game.zone_identities)
        ref = target.card_ref
        if isinstance(target, SoulTarget) and ref.card_id in BONUS_SOUL_REGISTRY:
            # Bonus souls have no deck; discarding permanently retires them.
            return self.destination in ("discard", "retired") and resolver.is_eligible(
                target, self.game
            )
        return zones.can_hold(ref) and resolver.is_eligible(target, self.game)

    def apply(self, ctx: GameState) -> None:
        if not self.validate(ctx):
            return
        game, target = self.game, self.target
        zones = game.zones
        if zones is None:
            return
        if isinstance(target, MonsterTarget):
            self._move_monster(target)
        elif isinstance(target, ItemTarget):
            items = ctx.get_player(target.player_id).items
            items.remove(
                next(item for item in items if item.card_ref == target.card_ref)
            )
            game.retire_play_card(target.card_ref, "item")
            zones.hold_detached(target.card_ref, zones.item_origin(target.card_ref))
            zones.move_held(target.card_ref.instance_id, self.destination, game.rng)
        elif isinstance(target, SoulTarget):
            ctx.get_player(target.player_id).souls.remove(target.card_ref)
            if retire_removed_bonus_soul(game, target.card_ref):
                return
            game.retire_play_card(target.card_ref, "soul")
            zones.hold_detached(target.card_ref, "monster")
            zones.move_held(target.card_ref.instance_id, self.destination, game.rng)

    def _move_monster(self, target: MonsterTarget) -> None:
        from foursouls.rulesets.common.combat import (
            activate_monster_in_slot,
            unregister_monster_abilities,
        )

        game = self.game
        zones = game.zones
        if zones is None:
            return
        slot = target.slot_index
        monster = zones.monster_slots.get(slot)
        if monster is None:
            return
        if game.combat is not None and game.combat.defender_slot == slot:
            game.combat.is_active = False
            game.combat = None
        unregister_monster_abilities(game, monster)
        uncovered = zones.monster_slots.remove_top(slot)
        zones.hold_detached(monster.card_ref, "monster")
        zones.move_held(monster.card_ref.instance_id, self.destination, game.rng)
        if uncovered is None:
            game.pending_monster_refills.add(slot)
        else:
            activate_monster_in_slot(game, slot, uncovered)


@dataclass(frozen=True, slots=True)
class MovePileTopEffect:
    game: Game
    target: PileTarget

    def validate(self, ctx: GameState) -> bool:
        zones = self.game.zones
        return zones is not None and zones.has_top(self.target, self.game.rng)

    def apply(self, ctx: GameState) -> None:
        zones = self.game.zones
        card = zones.move_top(self.target, self.game.rng) if zones else None
        if card is not None:
            self.game.emit(PileTopMoved(self.target.deck, self.target.pile, card))


@dataclass(frozen=True, slots=True)
class TransferItemEffect:
    """Give an item to a player or exchange two items simultaneously."""

    game: Game
    item: AnyTarget | None
    destination: AnyTarget | None
    allow_eternal_source: bool = False

    def _transfers(self) -> tuple[tuple[ItemTarget, PlayerId], ...]:
        item, destination = self.item, self.destination
        if not isinstance(item, ItemTarget) or not isinstance(
            destination, (PlayerTarget, ItemTarget)
        ):
            return ()
        if isinstance(destination, ItemTarget):
            return ((item, destination.player_id), (destination, item.player_id))
        return ((item, destination.player_id),)

    def validate(self, ctx: GameState) -> bool:
        transfers = self._transfers()
        resolver = TargetResolver(self.game.zone_identities)
        return bool(transfers) and all(
            recipient in ctx.turn_order
            and target.player_id != recipient
            and resolver.is_live_item(
                target,
                self.game,
                allow_eternal=self.allow_eternal_source and target == self.item,
            )
            for target, recipient in transfers
        )

    def apply(self, ctx: GameState) -> None:
        if not self.validate(ctx):
            return
        self.game.emit_simultaneous(commit_item_transfers(self.game, self._transfers()))


def commit_item_transfers(
    game: Game, transfers: tuple[tuple[ItemTarget, PlayerId], ...]
) -> tuple[ItemGiven, ...]:
    """Move a prevalidated batch and return its events after all items are rebound."""
    ctx = game.state
    moved = []
    for target, recipient in transfers:
        source = ctx.get_player(target.player_id)
        item = next(item for item in source.items if item.card_ref == target.card_ref)
        source.items.remove(item)
        moved.append((recipient, item))
    for recipient, item in moved:
        ctx.get_player(recipient).items.append(item)
    return tuple(
        ItemGiven(
            target.card_ref,
            target.player_id,
            recipient,
            game.rebind_item(target, recipient),
        )
        for target, recipient in transfers
    )
