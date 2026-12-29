"""Word the question and the buttons of a choice by what each answer does."""

from __future__ import annotations

from collections import Counter

from foursouls.engine.events import DamageUse
from foursouls.engine.observation import (
    ActionView,
    CombatPreviewView,
    DecisionView,
    Observation,
)
from foursouls.gui.story import name_of, protection, quoted_rule, tidy
from foursouls.model.commands import (
    ChooseTarget,
    DeclarePurchase,
    DeclineDecision,
    PlaceRevealedMonster,
)
from foursouls.model.decisions import DecisionKind
from foursouls.model.target import PileCardTarget
from foursouls.rulesets.common.choice_outcomes import (
    DamageOrder,
    FaceTrigger,
    RollOutcome,
)
from foursouls.text import catalog, text, word
from foursouls.text.cards import rolled_sentence


def question(view: Observation) -> str:
    """Ask a decision in one or two sentences that never say "decline"."""
    decision = view.decision
    if decision is None:
        return _ask_place(view)
    if decision.outcomes and isinstance(order := decision.outcomes[0], DamageOrder):
        return text("choice.ask_damage", who=_hurt(view, order))
    if decision.kind is DecisionKind.TRIGGER_ORDER:
        two = len(decision.abilities) == 2
        return text("choice.ask_first" if two else "choice.ask_last")
    if (top := _looked_at(view, decision)) is not None:
        source = decision.prompt.partition(":")[0]  # it starts with the card
        card, deck = _card_name(view, top), word("deck_name", top.deck)
        return tidy(text("choice.ask_look", source=source, deck=deck, card=card))
    # The prompt explains "declining" to the terminal. Here a button says it.
    asked = f"{decision.prompt.partition('. Declining ')[0]}."
    if decision.options < 2 and not decision.optional:
        return asked
    limit = "choice.or_nothing" if decision.optional else "choice.one_of"
    return f"{asked} {text(limit, n=decision.max_choices, options=decision.options)}"


def answer(view: Observation, action: ActionView) -> str:
    """Name an answer to a decision, or any other offered action."""
    decision, command = view.decision, action.command
    if decision is None:
        return _open_action(view, action)
    if isinstance(command, DeclineDecision):
        key = f"decline.{decision.purpose}"
        return text(
            key if key in catalog() else "decline.other",
            card=_card_name(view, _looked_at(view, decision)),
        )
    if not isinstance(command, ChooseTarget):
        return action.description
    if decision.abilities:
        return _order(view, decision, action)
    if decision.outcomes:
        return _outcome(view, decision, action)
    if _looked_at(view, decision) is not None:
        return text("choice.bottom", card=_card_name(view, command.target))
    return action.target_label or action.description


def _open_action(view: Observation, action: ActionView) -> str:
    """Name an action that answers no decision."""
    command = action.command
    if isinstance(command, PlaceRevealedMonster):
        return _place(view, command.slot_index)
    if isinstance(command, DeclarePurchase) and action.cost is not None:
        cents = next(p.cents for p in view.players if p.seat == view.viewer)
        if cents < action.cost:
            return text("choice.cannot_pay", cents=cents, n=action.cost)
    return action.description


# ─── A monster revealed from the deck ─────────────────────────────────────────


def revealed_note(view: Observation) -> str:
    """Give the numbers of the revealed card, as they will be on the table."""
    stats = view.revealed_stats
    if stats is None:
        return text("scene.event")
    evasions = sorted(set(stats.evasion))
    return text(
        "choice.revealed_stats",
        hp=stats.hp,
        attack=stats.attack,
        evasion=text("rule.or", others=evasions[0], last=evasions[-1])
        if len(evasions) > 1
        else evasions[0],
    )


def _ask_place(view: Observation) -> str:
    places = [a for a in view.actions if isinstance(a.command, PlaceRevealedMonster)]
    if view.revealed_monster is None or not places:
        return ""
    is_event = view.revealed_stats is None
    note = text("choice.revealed_event") if is_event else revealed_note(view)
    card = view.revealed_monster.name
    return text("choice.ask_place", card=card, note=note)


def _place(view: Observation, slot: int) -> str:
    covered = next((m.card.name for m in view.monsters if m.slot == slot), None)
    if covered is None:
        said = text("choice.place_empty", n=slot + 1)
    else:
        said = text("choice.cover", monster=covered, n=slot + 1)
    stats = view.revealed_stats
    if stats is None or len(set(stats.evasion)) == 1:
        return said
    return text("choice.place_evasion", place=said, evasion=stats.evasion[slot])


# ─── What a change does ───────────────────────────────────────────────────────


def _outcome(view: Observation, decision: DecisionView, action: ActionView) -> str:
    offered = [a for a in view.actions if isinstance(a.command, ChooseTarget)]
    index = offered.index(action)
    outcome = decision.outcomes[index]
    if isinstance(outcome, DamageOrder):
        return _damage_order(view, outcome)
    said = _changed_die(decision, outcome)
    if decision.forecasts:
        fight = decision.forecasts[index]
        return f"{said}: {_attack_result(fight, outcome)}"
    cards = (entry.source for entry in view.stack if entry.stack_id == outcome.stack_id)
    card = next(cards, None)
    effect = rolled_sentence(card.ref.card_id, outcome.counted) if card else ""
    more = f"{effect}{triggered(outcome.triggers, attack=False)}".strip()
    return f"{said}. {more}" if more else said


def _attack_result(fight: CombatPreviewView, outcome: RollOutcome) -> str:
    result = text("choice.would_hit" if fight.is_hit else "choice.would_miss")
    damage = expected_damage(fight, "scene.would_take")
    return f"{result}. {damage}{triggered(outcome.triggers, attack=True)}"


def triggered(triggers: tuple[FaceTrigger, ...], *, attack: bool) -> str:
    """Give the rules of the cards that act on the face of a die.

    In an attack they are above the damage on the stack, so they come before it.
    Only those of a death come after it.
    """
    said = ""
    for key, on_death in (("choice.comes_first", False), ("choice.also", True)):
        rules = [
            quoted_rule(trigger.source, trigger.controller, trigger.ability_id)
            for trigger in triggers
            if (trigger.on_death or not attack) is on_death
        ]
        if rules:
            said += " " + text(key, rule=_and(rules))
    return said


def _and(rules: list[str]) -> str:
    said = rules[0]
    for rule in rules[1:]:
        said = text("choice.and", first=said, then=rule)
    return said


def _changed_die(decision: DecisionView, die: RollOutcome) -> str:
    """Say what a die becomes. The ends of the die give one face for two changes."""
    n = str(die.value)
    if die.counted != die.value:
        n = text("scene.counts", n=die.value, counted=die.counted)
    faces = [o.value for o in decision.outcomes if isinstance(o, RollOutcome)]
    if die.added and faces.count(die.value) > 1:
        n = text("choice.die_added", n=n, added=f"{die.added:+d}")
    same = die.before == die.value
    return text("choice.die_kept" if same else "choice.die_set", before=die.before, n=n)


def expected_damage(fight: CombatPreviewView, key: str) -> str:
    """Say what a hit or a miss would deal, and what adds to it or prevents it."""
    hurt = fight.recipient_player or fight.monster.name
    said = [text(key, who=hurt, n=fight.damage)]
    if not fight.damage:
        said = [text("scene.no_damage")]
    elif fight.shields:
        for key, changing in (("scene.changes", True), ("scene.protections", False)):
            what = ", ".join(
                protection(s.kind, s.amount, s.source.name if s.source else "")
                for s in fight.shields
                if (s.kind == "modify") is changing
            )
            if what:
                said.append(text(key, what=what))
    return " ".join(said)


def _hurt(view: Observation, order: DamageOrder) -> str:
    if order.player is not None:
        return str(order.player)
    names = (m.card.name for m in view.monsters if m.slot == order.slot)
    return next(names, text("story.a_monster"))


def _damage_order(view: Observation, order: DamageOrder) -> str:
    """Say what a player or a monster takes if one effect applies first."""
    who, names = _hurt(view, order), [_effect_name(use) for use in order.uses]
    key = "choice.order" if order.damage else "choice.order_none"
    if order.asks_again:
        key = "choice.order_again"
    said = [text(key, uses=_in_order(names), who=who, n=order.damage)]
    for index, use in enumerate(order.uses):
        if use.kind == "prevent_on_roll":
            after = names[index + 1 :]
            key = "choice.order_die_before" if after else "choice.order_die"
            rest = _in_order(after) if after else ""
            said.append(text(key, face=use.amount, rest=rest))
    if order.cap:
        said.append(text("choice.order_cap", who=who, n=order.cap))
    if order.unused:
        unused = ", ".join(map(_effect_name, order.unused))
        said.append(text("choice.order_unused", uses=unused))
    return " ".join(said)


def _in_order(names: list[str]) -> str:
    said = names[0]
    for name in names[1:]:
        said = text("choice.order_then", first=said, then=name)
    return said


def _effect_name(use: DamageUse) -> str:
    amount = f"{use.amount:+d}" if use.kind == "modify" else use.amount
    return text(f"order.{use.kind}", n=amount, source=name_of(use.source))


def _looked_at(view: Observation, decision: DecisionView) -> PileCardTarget | None:
    """Return the card that a person may put on the bottom of its deck."""
    if decision.purpose != "look_and_bottom":
        return None
    targets = (getattr(action.command, "target", None) for action in view.actions)
    return next((t for t in targets if isinstance(t, PileCardTarget)), None)


def _card_name(view: Observation, target: object) -> str:
    """Name an offered card without its position in the deck."""
    for action in view.actions:
        if target is not None and getattr(action.command, "target", None) == target:
            return action.target_label.rpartition(" (")[0]
    return ""


def _order(view: Observation, decision: DecisionView, action: ActionView) -> str:
    """Say in which order abilities happen after a choice.

    The one chosen goes on the stack before the others, so it happens last.
    """
    names, count = [], Counter(decision.abilities)
    seen: Counter[str] = Counter()
    for ability in decision.abilities:
        seen[ability] += 1
        key = f"ability_name.{ability}"
        name = text(key) if key in catalog() else ability.replace("_", " ")
        if count[ability] > 1:
            name = text("choice.copy", name=name, n=seen[ability], of=count[ability])
        names.append(name)
    offered = [a for a in view.actions if isinstance(a.command, ChooseTarget)]
    chosen = offered.index(action)
    if len(names) != 2:
        return names[chosen]
    cards = [name.partition(": ")[0] for name in names]
    first, then = names if cards[0] == cards[1] else cards
    if chosen == 0:
        first, then = then, first
    return text("choice.first_then", first=first, then=then)
