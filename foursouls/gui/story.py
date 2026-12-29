"""Tell a person what happened, in sentences that need no knowledge of the engine.

It reads only the events that an Observation let one seat see, in their order. A
line is complete when it is told and never changes, so a client can show the new
ones one at a time.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from foursouls.cards.monsters import _REGISTRY as MONSTERS
from foursouls.cards.names import _STACK_LABELS, display_name, pretty_name
from foursouls.cli.render import render_event
from foursouls.engine import events as ev
from foursouls.engine.observation import (
    HiddenDraw,
    HiddenLootTransfer,
    HiddenPileLook,
    MonsterSurvived,
)
from foursouls.model.refs import CardId, CardRef, InstanceId, PlayerId
from foursouls.model.rolls import RollCategory, RollOperation
from foursouls.text import catalog, text, word
from foursouls.text.cards import (
    ability_sentence,
    activation_sentence,
    rolled_sentence,
    survival_sentence,
)


@dataclass(frozen=True, slots=True)
class Line:
    """One sentence. ``kind`` says how much it matters: turn, die, harm, death."""

    text: str
    kind: str = "plain"
    die: tuple[int, ...] = ()  # the face to show, after the one it had before


@dataclass(frozen=True, slots=True)
class Answer:
    """What a person chose, in the words of the button. Only that person reads it."""

    player: PlayerId
    text: str


Happening = ev.Event | Answer


@dataclass(slots=True)
class _Entry:
    stack_id: int
    label: str
    controller: PlayerId
    discarded: bool = False  # the card of a loot play has left for the discard
    told: bool = False  # a line has already said what it did
    harm: dict[object, str] = field(default_factory=dict)  # why someone is dying
    killer: str = ""  # the card that kills without damage
    item: CardId | None = None  # the item that a player used


def tidy(said: str) -> str:
    """Drop the full stop after a card whose name already closes the sentence."""
    return said.replace("!.", "!")


def tell(*parts: Iterable[Happening]) -> list[tuple[Line, ...]]:
    """Return the lines of each part. A later part remembers the earlier ones."""
    teller = _Teller()
    return [teller.part(part) for part in parts]


def protection(kind: str, amount: int, source: str) -> str:
    """Name what prevented or changed some damage."""
    key = f"protection.{kind}"
    number = f"{amount:+d}" if kind == "modify" else amount
    return text(key, n=number, source=source) if key in catalog() else source


def card_of(label: str) -> str:
    """Name the card behind an entry of the stack, or return an empty text."""
    kind, _, rest = label.partition(":")
    if label in _STACK_LABELS or kind == "Roll":
        return ""
    if kind == "PlayLoot":
        return pretty_name(rest)
    if kind == "Ability":
        return _ability_name(label).partition(": ")[0]
    return display_name(kind)


def _ability_id(label: str) -> str:
    # A triggered entry is "Ability:<ability_id>:<index>" or "<CARD_ID>: <ability_id>".
    return label.partition(":")[2].strip().split(":")[0]


def _ability_name(label: str) -> str:
    key = f"ability_name.{_ability_id(label)}"
    return text(key) if key in catalog() else ""


def _does(label: str, effect_type: str) -> bool:
    """Say whether an ability of a monster has an effect of a type."""
    wanted = _ability_id(label)
    return any(
        ability.ability_id == wanted
        and any(effect.type == effect_type for effect in ability.effects)
        for monster in MONSTERS.values()
        for ability in monster.abilities
    )


def _of_a_monster(label: str) -> bool:
    wanted = _ability_id(label)
    return any(a.ability_id == wanted for m in MONSTERS.values() for a in m.abilities)


def name_of(ref: CardRef | None) -> str:
    if ref is None or ref.card_id is None:
        return text("place.an_effect")
    return pretty_name(ref.card_id)


def quoted_rule(card: CardRef, owner: PlayerId | None, ability_id: str) -> str:
    """Quote the rule of a card, where "you" is its owner."""
    key = "story.ability" if owner is None else "story.ability_owned"
    rule = ability_sentence(ability_id)
    return text(key, player=owner or "", card=name_of(card), rule=rule)


def _source(event: ev.DamageOutcome) -> str:
    """Name where damage comes from: a card, a player, or a player's own card."""
    ref, player = event.source_card_ref, event.source_player_id
    owned = player is not None and event.source_zone != "monster_slot"
    if ref is None and owned:
        return str(player)
    if owned and event.source_monster_slot is None:
        return text("place.owned", player=player, name=name_of(ref))
    return name_of(ref)


@dataclass(slots=True)
class _Teller:
    lines: list[Line] = field(default_factory=list)
    stack: list[_Entry] = field(default_factory=list)
    last: _Entry | None = None  # the entry that left the stack most recently
    faces: dict[int, int] = field(default_factory=dict)  # each die as last shown
    rollers: dict[int, PlayerId] = field(default_factory=dict)
    harm: dict[object, str] = field(default_factory=dict)  # by player or slot
    doomed: dict[InstanceId, str] = field(default_factory=dict)  # killed, no damage
    held: ev.CardDiscarded | None = None  # it may be a card that is cancelled
    fought: str = ""  # the monster under attack
    killed: list[str] = field(default_factory=list)  # rewards: the last dies first
    draws: list[ev.CardDrawn | HiddenDraw] = field(
        default_factory=list
    )  # one effect, told at once

    def part(self, happenings: Iterable[Happening]) -> tuple[Line, ...]:
        start = len(self.lines)
        for happening in happenings:
            if not isinstance(happening, (ev.CardDrawn, HiddenDraw)):
                self.tell_draws()
            self.tell_held(happening)
            if (tell_it := _TOLD.get(type(happening))) is not None:
                tell_it(self, happening)
        self.tell_draws()
        self.tell_held()
        return tuple(self.lines[start:])

    def say(self, key: str, *, kind: str = "plain", die: tuple = (), **values) -> None:
        self.write(text(key, **values), kind, die)

    def write(self, said: str, kind: str = "plain", die: tuple = ()) -> None:
        self.lines.append(Line(tidy(said), kind, die))
        if self.stack:
            self.stack[-1].told = True

    def aside(self, key: str, **values) -> None:
        """Tell something that does not say what the top of the stack does.

        It is a new action, or what follows from an entry that has just left. The
        one below has still to happen, and then says what it does or shows its rule.
        """
        told = self.stack[-1].told if self.stack else False
        self.say(key, **values)
        if self.stack:
            self.stack[-1].told = told

    def as_in_the_terminal(self, event: ev.Event) -> None:
        said = render_event(event).strip().removeprefix("> ")
        self.explain(f"{said}.")

    def explain(self, said: str) -> None:
        """Tell what an ability does, with its card if no line has named it yet.

        A person who uses a card reads its name before. One that acts by itself
        has only this line.
        """
        entry = self.stack[-1] if self.stack else None
        by_itself = (
            entry is not None
            and entry.item is None
            and not entry.label.startswith("PlayLoot:")
        )
        card = self.acting_card if by_itself else ""
        if card and card not in said:
            said = text("story.by_itself", card=card, said=said)
        self.write(said)

    @property
    def acting_card(self) -> str:
        """The card whose effect is happening now: the top of the stack resolves."""
        return card_of(self.stack[-1].label) if self.stack else ""

    @property
    def dead(self) -> str:
        """The monster whose rewards are being given."""
        return self.killed[-1] if self.killed else text("story.a_monster")

    def rewarded(self, event: ev.MonsterRewardsGained) -> None:
        if (monster := name_of(event.card_ref)) in self.killed:
            self.killed.remove(monster)

    # ── Stack ───────────────────────────────────────────────────────────────

    def pushed(self, event: ev.StackItemPushed) -> None:
        entry = _Entry(event.stack_id, event.label, event.controller_id)
        if event.label == "PlayerDeath":
            entry.harm = dict(self.harm)
            if self.last is not None and _does(self.last.label, "kill_player"):
                entry.killer = card_of(self.last.label)
        self.stack.append(entry)

    def leave(self, stack_id: int) -> _Entry | None:
        entry = next((e for e in self.stack if e.stack_id == stack_id), None)
        if entry is not None:
            self.stack.remove(entry)
        self.last = entry
        return entry

    def resolved(self, event: ev.StackItemResolved) -> None:
        entry = self.leave(event.stack_id)
        if entry is None or (entry.told and not entry.label.startswith("PlayLoot:")):
            return
        if entry.label.startswith("PlayLoot:"):
            if not entry.discarded:
                card, player = card_of(entry.label), entry.controller
                self.aside("story.becomes_item", card=card, player=player)
        elif rule := (
            activation_sentence(entry.item)
            or ability_sentence(_ability_id(entry.label))
        ):
            self.quotes(entry, rule)

    def quotes(self, entry: _Entry, rule: str) -> None:
        """Tell the rule of a card, where "you" is the player who controls it."""
        card, owned = card_of(entry.label), not _of_a_monster(entry.label)
        key = "story.ability_owned" if owned else "story.ability"
        self.aside(key, player=entry.controller, card=card, rule=rule)

    def survives(self, event: MonsterSurvived) -> None:
        card = event.card_ref
        rule = survival_sentence(card.card_id)
        self.aside("story.ability", card=name_of(card), rule=rule)

    def cancelled(self, event: ev.StackItemCancelled) -> None:
        self.leave(event.stack_id)
        card, by = card_of(event.label), self.acting_card
        if card and by:
            self.say("story.cancels", by=by, card=card)
        elif card:
            self.say("story.cancelled", card=card)

    def fizzled(self, event: ev.EffectFizzled) -> None:
        self.leave(event.stack_id)
        if card := card_of(event.label):
            self.aside("story.no_effect", card=card)

    # ── Cards ───────────────────────────────────────────────────────────────

    def plays(self, event: ev.LootPlayed) -> None:
        self.aside(
            "story.plays", player=event.player_id, card=pretty_name(event.card_id)
        )

    def uses(self, event: ev.ItemActivated) -> None:
        item = CardId(event.source.partition(":")[2])
        self.aside("story.uses", player=event.player_id, card=pretty_name(item))
        if self.stack:
            self.stack[-1].item = item

    def discards(self, event: ev.CardDiscarded) -> None:
        if event.zone == "treasure_discard":
            return  # an item that is destroyed says so
        waiting = self.copies(event)
        if waiting and (len(waiting) > 1 or waiting[0] is not self.named_top()):
            self.held = event
        elif waiting:
            waiting[0].discarded = True  # a played card always goes there
        else:
            self.says_discard(event)

    def copies(self, event: ev.CardDiscarded) -> list[_Entry]:
        """Return the plays on the stack that a discarded card can be of."""
        played = f"PlayLoot:{event.card_id}"
        return [e for e in self.stack if e.label == played and not e.discarded]

    def named_top(self) -> _Entry | None:
        # What a card has just put on the stack is above it, and has no name.
        return next((e for e in reversed(self.stack) if card_of(e.label)), None)

    def tell_held(self, following: Happening | None = None) -> None:
        """Tell a discard, unless it is of the card that is cancelled next."""
        event, self.held = self.held, None
        if event is None or (
            isinstance(following, ev.StackItemCancelled)
            and following.label == f"PlayLoot:{event.card_id}"
        ):
            return
        top = self.named_top()
        if top is not None and top in self.copies(event):
            top.discarded = True
        else:
            self.says_discard(event)

    def says_discard(self, event: ev.CardDiscarded) -> None:
        card = pretty_name(event.card_id) if event.card_id else event.card_name
        player, by = event.player_id, self.acting_card
        if by:
            self.say("story.discards_for", player=player, card=card, source=by)
        else:
            self.say("story.discards", player=player, card=card)

    def drawn(self, event: ev.CardDrawn | HiddenDraw) -> None:
        if self.draws and _draw_group(self.draws[-1]) != _draw_group(event):
            self.tell_draws()
        self.draws.append(event)

    def tell_draws(self) -> None:
        if not self.draws:
            return
        first, draws = self.draws[0], tuple(self.draws)
        self.draws.clear()
        if isinstance(first, HiddenDraw):
            cards = text("story.loot_cards", n=len(draws))
        else:
            seen = (draw for draw in draws if isinstance(draw, ev.CardDrawn))
            cards = ", ".join(name_of(draw.card_ref) for draw in seen)
        player, by = first.player_id, self.acting_card
        if _draw_group(first)[1]:
            self.aside("story.reward", player=player, reward=cards, monster=self.dead)
        elif by:
            self.say("story.draws_with", player=player, cards=cards, source=by)
        else:
            self.say("story.draws", player=player, cards=cards)

    # ── Dice ────────────────────────────────────────────────────────────────

    def rolled(self, event: ev.RollPlaced) -> None:
        self.faces[event.stack_id] = event.value
        self.rollers[event.stack_id] = event.roller
        key = "story.rolls"
        if event.category is RollCategory.ATTACK and self.fought:
            key = "story.rolls_attack"
        values = {"player": event.roller, "n": event.value, "monster": self.fought}
        self.write(text(key, **values), "die", (event.value,))

    def die_changed(self, event: ev.RollModified) -> None:
        self.faces[event.stack_id] = event.value
        key = "story.die_changed"
        if event.before == event.value:
            key = "story.die_same"
        elif event.operation is RollOperation.REROLL:
            key = "story.die_rerolled"
        values = {
            "by": self.acting_card or event.actor,
            "player": self.rollers.get(event.stack_id, event.actor),
            "before": event.before,
            "n": event.value,
        }
        self.write(text(key, **values), "die", (event.before, event.value))

    def die_final(self, event: ev.RollFinalized) -> None:
        shown = self.faces.pop(event.stack_id, event.value)
        self.rollers.pop(event.stack_id, None)
        if shown != event.value:
            faces = (shown, event.value)
            self.say(
                "story.die_counts",
                kind="die",
                die=faces,
                player=event.roller,
                n=event.value,
            )
        if event.category is RollCategory.ATTACK or event.source_ref is None:
            return  # the result of an attack has an event of its own
        card, n = name_of(event.source_ref), event.value
        effect = rolled_sentence(event.source_ref.card_id, n)
        self.say(
            "story.die_result", kind="die", die=(n,), card=card, n=n, effect=effect
        )

    def die_cancelled(self, event: ev.RollCancelled) -> None:
        self.faces.pop(event.stack_id, None)
        player = self.rollers.pop(event.stack_id, None)
        if player is not None:
            self.say("story.die_cancelled", player=player)

    # ── Attacks, damage and deaths ──────────────────────────────────────────

    def attacks(self, event: ev.CombatEntered) -> None:
        self.fought = display_name(event.monster_name)
        self.say(
            "story.attacks",
            player=event.attacker_id,
            monster=self.fought,
            hp=event.monster_hp,
            evasion=event.monster_evade,
        )

    def attack_result(self, event: ev.CombatRollResult) -> None:
        self.write(
            text(
                "story.hits" if event.is_hit else "story.misses",
                player=event.attacker_id,
                n=event.roll,
                monster=self.fought or text("story.a_monster"),
                evasion=event.evade,
            ),
            "die",
            (event.roll,),
        )

    def damage(self, event: ev.DamageOutcome) -> None:
        player, source, n = event.target_player_id, _source(event), event.committed
        hurt = str(player) if player is not None else name_of(event.target_card_ref)
        if n:
            victim = event.target_monster_slot if player is None else player
            self.harm[victim] = text("story.cause", n=n, source=source)
        changed = [
            protection(use.kind, use.amount, name_of(use.source)) for use in event.used
        ]
        values = {"player": hurt, "n": n, "source": source}
        if n == event.attempted and not changed:
            self.write(text("story.damage", **values), "harm")
            return
        why = ", ".join(changed) or text("place.an_effect")
        key = "story.damage_changed" if n else "story.no_damage"
        values |= {"attempted": event.attempted, "why": why}
        self.write(text(key, **values), "harm")

    def pays_hp(self, event: ev.HpPaid) -> None:
        cause = text("story.cause_paid", n=event.amount)
        self.harm[event.player_id] = cause
        self.as_in_the_terminal(event)

    def player_dies(self, event: ev.PlayerDied) -> None:
        # The event names the attacked monster, even when something else killed.
        # The entry of the death remembers what had happened when it was made.
        death = self.stack[-1] if self.stack else None
        cause = death.harm.get(event.player_id, "") if death else ""
        if death is not None and death.killer:
            cause = text("story.cause_killed", source=death.killer)
        self.dies(str(event.player_id), cause)

    def monster_dies(self, event: ev.MonsterDied) -> None:
        self.killed.append(name_of(event.card_ref))
        wound = self.harm.pop(event.slot_index, "")
        self.dies(self.dead, self.doomed.pop(event.card_ref.instance_id, wound))

    def destroyed(self, event: ev.DestructionCommitted) -> None:
        card, by = name_of(event.card_ref), self.acting_card
        monster = MONSTERS.get(event.card_ref.card_id or CardId(""))
        if self.stack and _does(self.stack[-1].label, "destroy_soul"):
            self.say("story.soul_destroyed", card=card, source=by)
        elif monster is None or monster.is_curse:
            self.as_in_the_terminal(event)
        elif card == by:  # its rule comes next, then its death
            self.doomed[event.card_ref.instance_id] = text("story.cause_rule")
        elif by:
            cause = text("story.cause_killed", source=by)
            self.doomed[event.card_ref.instance_id] = cause

    def dies(self, who: str, cause: str) -> None:
        if cause:
            self.say("story.dies", kind="death", who=who, cause=cause)
        else:
            self.say("story.dies_unknown", kind="death", who=who)

    def death_penalty(self, event: ev.DeathPenaltyPaid) -> None:
        lost = [
            name_of(ref) for ref in (event.item_destroyed, event.loot_discarded) if ref
        ]
        if event.cents_lost:
            lost.append(text("reward.coins", n=event.cents_lost))
        player = event.player_id
        if lost:
            self.aside(
                "story.penalty", kind="death", player=player, lost=", ".join(lost)
            )
        else:
            self.aside("story.penalty_nothing", kind="death", player=player)

    # ── Coins, shop and board ───────────────────────────────────────────────

    def gains(self, event: ev.CoinsGained) -> None:
        if not event.cents:
            return
        player, reward = event.player_id, text("reward.coins", n=event.cents)
        if event.reason == "monster_kill":
            self.aside("story.reward", player=player, reward=reward, monster=self.dead)
        elif by := self.acting_card:
            self.say("story.gains_from", player=player, reward=reward, source=by)
        else:
            self.say("story.gains", player=player, reward=reward)

    def loses(self, event: ev.CoinsLost) -> None:
        if not event.amount or event.reason == "death_penalty":
            return  # the penalty is told as a whole
        player, n, by = event.player_id, event.amount, self.acting_card
        if by:
            self.say("story.loses_to", player=player, n=n, source=by)
        else:
            self.say("story.loses", player=player, n=n)

    def spends(self, event: ev.CoinsSpent) -> None:
        if event.reason not in ("shop_buy", "treasure_deck_buy"):
            self.say("story.spends", player=event.player_id, n=event.amount)

    def buys(self, event: ev.ShopBought) -> None:
        card, player, n = name_of(event.card_ref), event.player_id, event.cost
        if event.slot_index is None:
            self.say("story.buys_from_deck", player=player, card=card, n=n)
        else:
            self.say("story.buys", player=player, card=card, n=n)

    def buys_nothing(self, event: ev.PurchaseFailed) -> None:
        if event.cost is None:
            self.say("story.nothing_to_buy", player=event.player_id)
        else:
            self.say("story.cannot_pay", player=event.player_id, n=event.cost)

    def monster_enters(self, event: ev.MonsterEnteredActiveSlot) -> None:
        self.harm.pop(event.slot_index, None)
        self.aside(
            "story.monster_enters",
            monster=name_of(event.card_ref),
            n=event.slot_index + 1,
        )

    def looks(self, event: ev.PileObserved) -> None:
        if event.viewer is None:
            self.as_in_the_terminal(event)
            return
        self.explain(
            text(
                "story.sees",
                player=event.viewer,
                deck=word("deck_name", event.deck),
                pile=word("pile", event.pile),
                cards=", ".join(map(name_of, event.cards)) or text("cards.empty"),
            )
        )

    def sees_hand(self, event: ev.HandObserved) -> None:
        cards = ", ".join(map(name_of, event.cards)) or text("cards.empty")
        values = {"player": event.viewer, "owner": event.player_id, "cards": cards}
        self.explain(text("story.sees_hand", **values))

    def draws_too_few(self, event: ev.RewardDrawShortfall) -> None:
        self.aside(
            "story.draws_too_few",
            player=event.player_id,
            n=event.drawn,
            wanted=event.requested,
            deck=word("deck_name", event.deck),
        )

    def turn(self, event: ev.TurnStarted) -> None:
        self.harm.clear()  # everyone has healed
        self.doomed.clear()
        self.killed.clear()
        self.say("story.turn", kind="turn", n=event.turn_number, player=event.player_id)

    def answers(self, answer: Answer) -> None:
        self.aside(
            "story.chooses", player=answer.player, card=answer.text.removesuffix(".")
        )


def _draw_group(event: ev.CardDrawn | HiddenDraw) -> tuple[object, ...]:
    """Tell apart draws that need a line of their own."""
    if isinstance(event, HiddenDraw):
        return event.player_id, event.loot_reward, HiddenDraw
    return event.player_id, event.source.startswith("monster_kill"), event.source


def _plain(key: str, *names: str) -> Callable[[_Teller, ev.Event], None]:
    """Tell an event with the values that it holds under the same names."""

    def tell_it(teller: _Teller, event: ev.Event) -> None:
        teller.say(key, **{name: getattr(event, f"{name}_id") for name in names})

    return tell_it


# What a type of event says. A visible one that is not here says nothing on purpose:
# see SILENT.
_TOLD: dict[type, Callable[[_Teller, Any], None]] = {
    Answer: _Teller.answers,
    HiddenDraw: _Teller.drawn,
    HiddenLootTransfer: _Teller.as_in_the_terminal,
    HiddenPileLook: _Teller.as_in_the_terminal,
    MonsterSurvived: _Teller.survives,
    ev.AttackDeclared: _plain("story.will_attack", "player"),
    ev.CappedPreventionGranted: _Teller.as_in_the_terminal,
    ev.CardDiscarded: _Teller.discards,
    ev.CardDrawn: _Teller.drawn,
    ev.CharacterActivated: _plain("story.extra_loot", "player"),
    ev.CoinsGained: _Teller.gains,
    ev.CoinsLost: _Teller.loses,
    ev.CoinsSpent: _Teller.spends,
    ev.CombatEntered: _Teller.attacks,
    ev.CombatRollResult: _Teller.attack_result,
    ev.DamageOutcome: _Teller.damage,
    ev.DeathPenaltyPaid: _Teller.death_penalty,
    ev.DestructionCommitted: _Teller.destroyed,
    ev.EffectFizzled: _Teller.fizzled,
    ev.EventEntered: lambda teller, event: teller.aside(
        "story.event", card=name_of(event.card_ref)
    ),
    ev.GameSetupCompleted: lambda teller, event: teller.say("story.begins"),
    ev.GameWon: lambda teller, event: teller.aside(
        "story.wins", kind="death", player=event.player_id, n=event.soul_count
    ),
    ev.HandObserved: _Teller.sees_hand,
    ev.HpPaid: _Teller.pays_hp,
    ev.ItemActivated: _Teller.uses,
    ev.ItemFound: _Teller.as_in_the_terminal,
    ev.ItemGiven: _Teller.as_in_the_terminal,
    ev.ItemVoteCast: _Teller.as_in_the_terminal,
    ev.LootPlayed: _Teller.plays,
    ev.LootTransferred: _Teller.as_in_the_terminal,
    ev.MonsterDied: _Teller.monster_dies,
    ev.MonsterEnteredActiveSlot: _Teller.monster_enters,
    ev.MonsterRewardsGained: _Teller.rewarded,
    ev.PileObserved: _Teller.looks,
    ev.PileTopMoved: _Teller.as_in_the_terminal,
    ev.PlayerDied: _Teller.player_dies,
    ev.PreventionGranted: _Teller.as_in_the_terminal,
    ev.PurchaseDeclared: _plain("story.will_buy", "player"),
    ev.PurchaseFailed: _Teller.buys_nothing,
    ev.RewardDrawShortfall: _Teller.draws_too_few,
    ev.RollCancelled: _Teller.die_cancelled,
    ev.RollFinalized: _Teller.die_final,
    ev.RollModified: _Teller.die_changed,
    ev.RollPlaced: _Teller.rolled,
    ev.ShopBought: _Teller.buys,
    ev.SoulGranted: lambda teller, event: teller.aside(
        "story.soul", player=event.player_id, card=name_of(event.card_ref)
    ),
    ev.StackItemCancelled: _Teller.cancelled,
    ev.StackItemPushed: _Teller.pushed,
    ev.StackItemResolved: _Teller.resolved,
    ev.TurnStarted: _Teller.turn,
}

# Steps of the engine that another line already tells, or that change nothing.
SILENT: Sequence[type[ev.Event]] = (
    ev.ActivePlayerChanged,
    ev.AllPlayersPassed,
    ev.DamageDealt,  # DamageOutcome has its source as well
    ev.DecisionCompleted,  # an Answer has the words of the button
    ev.PhaseChanged,
    ev.PriorityPassed,
    ev.TurnEnded,
)
