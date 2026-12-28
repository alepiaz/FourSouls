"""Word the question and the buttons of a choice by what each answer does."""

from __future__ import annotations

from collections import Counter

from foursouls.engine.observation import ActionView, DecisionView, Observation
from foursouls.gui.story import tidy
from foursouls.model.commands import ChooseTarget, DeclineDecision
from foursouls.model.decisions import DecisionKind
from foursouls.model.target import PileCardTarget
from foursouls.text import catalog, text, word


def question(view: Observation) -> str:
    """Ask a decision in one or two sentences that never say "decline"."""
    decision = view.decision
    if decision is None:
        return ""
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
        return action.description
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
    if _looked_at(view, decision) is not None:
        return text("choice.bottom", card=_card_name(view, command.target))
    return action.target_label or action.description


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
