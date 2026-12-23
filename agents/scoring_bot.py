"""A bot that buys, uses items, plays loot and attacks by scoring each offer.

A score is roughly what a command is worth to the seat, in cents. The bot takes the
best one and lets its own RNG choose between equals. It reads only the seat's
``Observation``: what a card does comes from the rules printed on a visible card, so
no card has a rule of its own here.

It prices the effects in ``_EFFECTS``. Loot and taps with any other effect are used
when they need no target. Of an item it uses only the plain tap: an ability with its
own ID can have a price, which the view does not give as a number.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import cache

from foursouls.engine.observation import (
    ActionView,
    CardView,
    MonsterView,
    Observation,
    PlayerView,
)
from foursouls.engine.rng import RNG
from foursouls.model.commands import (
    ActivateCharacterAbility,
    ActivateItem,
    AttackMonster,
    AttackMonsterDeck,
    BuyShop,
    ChooseTarget,
    Command,
    DeclareAttack,
    DeclineDecision,
    EndTurn,
    PassPriority,
    PlaceRevealedMonster,
    PlayLoot,
)
from foursouls.model.refs import PlayerId
from foursouls.model.stack_metadata import StackKind
from foursouls.model.target import (
    HandCardTarget,
    ItemTarget,
    MonsterTarget,
    PlayerTarget,
    RollTarget,
    SoulTarget,
    StackItemTarget,
)

LOOT, TREASURE, SOUL, COIN_ROLL = 3, 10, 20, 3.5  # worth in cents
# Order of the commands without a price. Anything useful comes before the attack,
# which can end the turn, and a useless command is worse than passing.
USELESS, PASS, END_TURN, ATTACK, TAP_CHARACTER = 0, 0.1, 0.2, 0.3, 0.5
UNPRICED = 1  # an effect that this bot does not know
WOUND = 1  # damage that does not kill: it heals at the end of the turn
NEVER = 50  # blows needed by an attack that deals no damage

Target = object | None
Fighter = PlayerView | MonsterView


def scoring_policy(rng: RNG) -> Callable[[Observation], Command]:
    """Build the policy of one seat, with the RNG that breaks its ties."""

    def choose_command(view: Observation) -> Command:
        scores = [_score(view, action) for action in view.actions]
        best = max(scores)
        tied = [
            action.command
            for action, score in zip(view.actions, scores, strict=True)
            if score == best
        ]
        return tied[0] if len(tied) == 1 else rng.choice(tied)

    return choose_command


def _score(view: Observation, action: ActionView) -> float:
    waiting = any(
        entry.controller == view.viewer
        and entry.kind in (StackKind.LOOT_PLAY, StackKind.ACTIVATED_ABILITY)
        for entry in view.stack
    )
    # See what the last card or ability did before using another one.
    if waiting and isinstance(
        action.command, (PlayLoot, ActivateItem, ActivateCharacterAbility)
    ):
        return USELESS
    return _COMMANDS[type(action.command)](view, action)


# ── Printed rules ───────────────────────────────────────────────────────────


@cache
def _rules(instructions: tuple[str, ...]) -> tuple[dict, ...]:
    """Read the rules that a card prints as JSON, without its plain text."""
    return tuple(json.loads(text) for text in instructions if text.startswith("{"))


def _me(view: Observation) -> PlayerView:
    return _player(view, view.viewer)


def _player(view: Observation, seat: PlayerId) -> PlayerView:
    return next(player for player in view.players if player.seat == seat)


# ── Fights ──────────────────────────────────────────────────────────────────


def _blows(target: Fighter, amount: int) -> int:
    """Count the hits of ``amount`` damage that kill ``target``."""
    cap = target.damage_cap if isinstance(target, PlayerView) else 0
    dealt = min(amount, cap) if cap else amount
    if dealt <= 0:
        return NEVER
    health = max(1, target.hp + target.prevent_damage)
    return target.prevent_damage_instances + -(-health // dealt)


def _hit_faces(attacker: PlayerView, required_roll: int) -> int:
    """Count the faces of the die that hit, with the bonus of the items in play."""
    if required_roll > 6:
        return 0  # no bonus takes a roll above 6
    bonus = sum(
        effect["amount"]
        for item in attacker.items
        for rule in _rules(item.instructions)
        if not rule.get("conditions")
        for effect in rule.get("effects", ())
        if effect["type"] == "modify_attack_roll"
    )
    return min(6, max(0, 7 - required_roll + bonus))


@cache
def _win_chance(faces: int, hits: int, misses: int) -> float:
    """Give the chance of rolling ``hits`` hits before ``misses`` misses."""
    if hits == 0 or misses == 0:
        return float(hits == 0)
    # Sums and products only, so every machine gets the same number.
    return (
        faces * _win_chance(faces, hits - 1, misses)
        + (6 - faces) * _win_chance(faces, hits, misses - 1)
    ) / 6


def _reward(monster: MonsterView) -> float:
    coins, loot, treasure, soul = monster.reward
    coins += COIN_ROLL * monster.reward_coin_roll
    return coins + LOOT * loot + TREASURE * treasure + SOUL * soul


def _death_cost(player: PlayerView) -> int:
    """Price a death: the wound, then 1 cent, 1 loot card and 1 item if it has them."""
    items = any(not item.eternal for item in player.items)
    lost = min(1, player.cents) + LOOT * (player.hand_size > 0) + TREASURE * items
    return WOUND + lost


def _fight_value(view: Observation, monster: MonsterView) -> float:
    me = _me(view)
    chance = _win_chance(
        _hit_faces(me, monster.evade + monster.evade_bonus),
        _blows(monster, me.attack + me.attack_bonus),
        _blows(me, monster.attack + monster.attack_bonus),
    )
    return chance * _reward(monster) - (1 - chance) * _death_cost(me)


def _slot_value(view: Observation, slot: int) -> float:
    """Price a fight with the monster in ``slot``, or 0 if there is none."""
    monsters = (monster for monster in view.monsters if monster.slot == slot)
    monster = next(monsters, None)
    return 0 if monster is None else _fight_value(view, monster)


# ── Effects ─────────────────────────────────────────────────────────────────


def _damage_value(view: Observation, target: Fighter, amount: int) -> float:
    """Price ``amount`` damage: good on rivals and on the monsters of my turn."""
    shielded = target.prevent_damage_instances or amount <= target.prevent_damage
    if shielded or target.hp <= 0:
        return 0
    lethal = _blows(target, amount) == 1
    if isinstance(target, PlayerView):
        return (-1 if target.seat == view.viewer else 1) * (
            _death_cost(target) if lethal else WOUND
        )
    # The active player gets the rewards of a monster, however it dies.
    return (1 if view.active == view.viewer else -1) * (
        _reward(target) if lethal else WOUND
    )


def _fighter(view: Observation, target: Target) -> Fighter:
    if isinstance(target, PlayerTarget):
        return _player(view, target.player_id)
    assert isinstance(target, MonsterTarget)
    return next(m for m in view.monsters if m.slot == target.slot_index)


def _gain(_view: Observation, effect: dict, _target: Target) -> float:
    return effect["amount"]


def _damage(view: Observation, effect: dict, target: Target) -> float:
    return _damage_value(view, _fighter(view, target), effect["amount"])


def _damage_all(view: Observation, effect: dict, _target: Target) -> float:
    return sum(
        _damage_value(view, target, effect["amount"])
        for target in (*view.players, *view.monsters)
    )


def _prevent(view: Observation, effect: dict, target: Target) -> float:
    """Price a shield by the attack damage that waits on the stack."""
    attack = view.combat_preview
    if attack is None or not attack.finalized:
        return USELESS
    fighter = _fighter(view, target)
    threatened = (
        attack.is_hit and fighter.slot == attack.slot
        if isinstance(fighter, MonsterView)
        else fighter.seat == attack.recipient_player
    )
    if not threatened:
        return USELESS
    left = 0 if effect.get("entire_instance") else attack.damage - effect["amount"]
    return _damage_value(view, fighter, left) - _damage_value(
        view, fighter, attack.damage
    )


def _reroll(view: Observation, effect: dict, target: Target) -> float:
    """Price another attack roll by the faces that would turn a bad one."""
    attack = view.combat_preview
    assert isinstance(target, RollTarget)
    if effect.get("operation", "reroll") != "reroll":
        return USELESS
    if attack is None or attack.roll is None or attack.roll_stack_id != target.stack_id:
        return USELESS
    faces = _hit_faces(_player(view, attack.attacker), attack.required_roll)
    mine = attack.attacker == view.viewer
    # The preview leaves out the bonus that items add to the final roll.
    if (attack.roll > 6 - faces) == mine:
        return USELESS
    return faces if mine else 6 - faces


def _cancel(view: Observation, _effect: dict, target: Target) -> float:
    assert isinstance(target, StackItemTarget)
    entry = next(entry for entry in view.stack if entry.stack_id == target.stack_id)
    return USELESS if entry.controller == view.viewer else LOOT


_EFFECTS: dict[str, Callable[[Observation, dict, Target], float]] = {
    "gain_cents": _gain,
    "deal_damage_to_target": _damage,
    "aoe_damage": _damage_all,
    "prevent_damage_to_target": _prevent,
    "control_roll": _reroll,
    "reroll": _reroll,
    "cancel_stack_item": _cancel,
}


def _use(view: Observation, rules: tuple[dict, ...], target: Target) -> float:
    """Price the use of a card on a target."""
    known = [rule for rule in rules if rule.get("type") in _EFFECTS]
    if not known:
        return UNPRICED if target is None else USELESS
    return sum(_EFFECTS[rule["type"]](view, rule, target) for rule in known)


# ── Commands ────────────────────────────────────────────────────────────────


def _play_loot(view: Observation, action: ActionView) -> float:
    command = action.command
    assert isinstance(command, PlayLoot)
    card = next(card for card in view.hand if card.ref == command.card_ref)
    return _use(view, _rules(card.instructions), command.target)


def _activate_item(view: Observation, action: ActionView) -> float:
    command = action.command
    assert isinstance(command, ActivateItem)
    if action.ability != "tap":
        return USELESS
    item = next(i for i in _me(view).items if i.ref.instance_id == command.instance_id)
    return _use(view, _rules(item.instructions), command.target)


def _tap_character(view: Observation, _action: ActionView) -> float:
    """Ask for another loot play on its own turn, once it cannot play more."""
    playable = any(isinstance(action.command, PlayLoot) for action in view.actions)
    needed = view.active == view.viewer and view.hand and not playable
    return TAP_CHARACTER if needed else USELESS


def _attack(view: Observation, action: ActionView) -> float:
    command = action.command
    assert isinstance(command, AttackMonster)
    return _slot_value(view, command.slot_index)


def _place(view: Observation, action: ActionView) -> float:
    """Cover the monster that is the worst to fight."""
    command = action.command
    assert isinstance(command, PlaceRevealedMonster)
    return -_slot_value(view, command.slot_index)


def _worth(view: Observation, card: CardView) -> float:
    """Price a loot card in hand by the cents it gives, or as any loot card."""
    rules = _rules(card.instructions)
    cents = sum(r["amount"] for r in rules if r.get("type") == "gain_cents")
    return cents or LOOT


def _choose(view: Observation, action: ActionView) -> float:
    """Keep its own cards and take from rivals. Other choices are equal."""
    command = action.command
    assert isinstance(command, ChooseTarget)
    target = command.target
    if isinstance(target, HandCardTarget):
        # A rival's hand is hidden, so its cards all have the same price.
        own = (card for card in view.hand if card.ref == target.card_ref)
        card = next(own, None)
        price = LOOT if card is None else _worth(view, card)
    elif isinstance(target, (ItemTarget, SoulTarget)):
        price = TREASURE if isinstance(target, ItemTarget) else SOUL
    else:
        return 0
    return -price if target.player_id == view.viewer else price


_COMMANDS: dict[type[Command], Callable[[Observation, ActionView], float]] = {
    PassPriority: lambda _view, _action: PASS,
    EndTurn: lambda _view, _action: END_TURN,
    DeclareAttack: lambda _view, _action: ATTACK,
    AttackMonsterDeck: lambda _view, _action: 0,  # better than a losing fight
    DeclineDecision: lambda _view, _action: 0,
    AttackMonster: _attack,
    PlaceRevealedMonster: _place,
    BuyShop: lambda _view, _action: TREASURE,
    PlayLoot: _play_loot,
    ActivateItem: _activate_item,
    ActivateCharacterAbility: _tap_character,
    ChooseTarget: _choose,
}
