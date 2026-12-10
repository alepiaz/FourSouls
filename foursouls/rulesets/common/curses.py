from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from foursouls.cards.monsters import get_monster_def, is_curse
from foursouls.model.abilities import AbilityDefinition, AbilitySource
from foursouls.model.refs import CardRef, PlayerId
from foursouls.model.target import CurseTarget, MonsterTarget

if TYPE_CHECKING:
    from foursouls.engine.game_loop import Game
    from foursouls.model.game_state import GameState


CURSE_ENTRY = AbilityDefinition.model_validate(
    {
        "ability_id": "curse_entry",
        "kind": "triggered",
        "trigger": {"type": "event", "event_type": "EventEntered"},
        "conditions": [{"type": "event_source_is_ability_source"}],
        "targets": [{"type": "chosen_player", "stage": "resolution"}],
        "effects": [{"type": "assign_curse"}],
    }
)

CURSE_DISCARD = AbilityDefinition.model_validate(
    {
        "ability_id": "curse_discard",
        "kind": "triggered",
        "trigger": {"type": "event", "event_type": "PlayerDied"},
        "conditions": [{"type": "triggering_player_is_controller"}],
        "effects": [{"type": "discard_curse"}],
    }
)


def register_curse(game: Game, owner: PlayerId, ref: CardRef) -> None:
    definition = get_monster_def(ref.card_id)
    if not definition.is_curse:
        raise ValueError(f"{ref.card_id} is not a curse")
    source = game.zone_identities.enter(
        ref, zone="curse", target=CurseTarget(owner, ref)
    )
    game.event_dispatcher.register_source(
        source, (*definition.abilities, CURSE_DISCARD), owner
    )


@dataclass(slots=True)
class CurseMovement:
    game: Game
    source: AbilitySource
    recipient: PlayerId | None = None

    def validate(self, ctx: GameState) -> bool:
        target = self.game.zone_identities.resolve(self.source.zone_entry_id)
        if self.game.zones is None or (
            self.recipient is not None and self.recipient not in ctx.players
        ):
            return False
        if isinstance(target, CurseTarget):
            return (
                self.recipient != target.player_id
                and target.card_ref in ctx.get_player(target.player_id).curses
            )
        if isinstance(target, MonsterTarget) and self.recipient is not None:
            monster = self.game.zones.monster_slots.get(target.slot_index)
            return (
                monster is not None
                and monster.zone_entry_id == self.source.zone_entry_id
                and is_curse(monster.card_ref.card_id)
            )
        return False

    def apply(self, ctx: GameState) -> None:
        from foursouls.rulesets.common.combat import activate_monster_in_slot

        game = self.game
        zones = game.zones
        if zones is None or not self.validate(ctx):
            return
        target = game.zone_identities.resolve(self.source.zone_entry_id)
        if not isinstance(target, (CurseTarget, MonsterTarget)):
            return
        uncovered = None
        ref = self.source.card_ref
        game.leave_zone_entry(self.source.zone_entry_id)
        if isinstance(target, CurseTarget):
            ctx.get_player(target.player_id).curses.remove(ref)
        else:
            uncovered = zones.monster_slots.remove_top(target.slot_index)
        if self.recipient is None:
            zones.monster_discard.add(ref)
        else:
            ctx.get_player(self.recipient).curses.append(ref)
            register_curse(game, self.recipient, ref)
        if isinstance(target, MonsterTarget):
            if uncovered is None:
                game.pending_monster_refills.add(target.slot_index)
            else:
                activate_monster_in_slot(game, target.slot_index, uncovered)
