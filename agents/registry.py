"""The policies that a batch run can seat, by the name its results record."""

from collections.abc import Callable

from agents import combat_bot, economy_bot, pass_bot
from agents.scoring_bot import scoring_policy
from foursouls.engine.observation import Observation
from foursouls.engine.rng import RNG
from foursouls.model.commands import Command

Policy = Callable[[Observation], Command]

# A factory builds one policy for one seat of one game. Its RNG belongs to that
# policy alone, so a policy that draws numbers cannot move the referee's dice or
# shuffles. Only the scoring bot draws numbers.
POLICIES: dict[str, Callable[[RNG], Policy]] = {
    "combat": lambda _rng: combat_bot.choose_command,
    "economy": lambda _rng: economy_bot.choose_command,
    "pass": lambda _rng: pass_bot.choose_command,
    "scoring": scoring_policy,
}
