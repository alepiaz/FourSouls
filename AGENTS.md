# Four Souls engineering instructions

Build a rules-faithful, deterministic card engine that can support large-scale simulation. Challenge assumptions that threaten rules fidelity, reproducibility, or maintainability. Prefer reusable mechanics and existing contracts over card-specific branches, speculative layers, or unmeasured optimizations.

## Scope and evidence

- Use [ROADMAP.md](ROADMAP.md) as the delivery plan and the only source for priorities, status and order. Identify the relevant milestone, dependencies, and exit tests before editing. Confirm prerequisites in production code and tests. Preserve milestone boundaries and obtain explicit authorization before adding IDs, reordering work, or expanding scope.
- Use [IMPL_STATUS.md](IMPL_STATUS.md) for architecture and implementation evidence and [EFFECT_INVENTORY.md](EFFECT_INVENTORY.md) for capability and card status. Distinguish an available primitive, demo wiring, and verified card behavior. Preserve [BASE_GAME_V2_AUDIT.md](BASE_GAME_V2_AUDIT.md) as a historical snapshot.
- Resolve rules questions against the [official extended rulebook](https://foursouls.com/rules/extended-rulebook/) and official card text for the relevant edition. Treat [Rules.md](Rules.md) as a local summary. State any unresolved interpretation, deliberate deviation, or current limitation. Preserve timing and behavior during refactors.

## Read by section

The project documents are long. List the headings with `grep -n '^#' FILE`, or search for an ID or a name, then read only the parts that match. Follow a link or search again when a part points elsewhere.

- **Roadmap task:** in ROADMAP.md, its entry, the entries it needs, the rows of its owner in Open follow-ups and Decisions, Delivery principles, Definition of Done, and Roadmap maintenance and agent handoff. Read the whole file only to change the queue, such as a new entry or a new order.
- **Card:** every line of EFFECT_INVENTORY.md and BASE_GAME_V2_AUDIT.md with its `b2-…` ID or its name.
- **Engine or rules:** in IMPL_STATUS.md, Shared execution contracts and the section of the owner or topic. In Rules.md, the topic. The rule-by-rule sections of IMPL_STATUS.md and the engine notes of the audit are historical, so check them against the code.
- **Checks:** Reproduce and verify in CODE_QUALITY.md.

## Engine contracts

- Keep declarative card data in `foursouls/data/` and use the loaders, validation, registries, and builders in `foursouls/cards/` and `foursouls/engine/`. Keep definitions separate from runtime objects. Preserve physical card IDs across movement and use deterministic zone incarnations, ability identities, and stack entry identities where the relevant contract provides them.
- Keep typed commands, events, targets, and metadata at the relevant boundaries. Centralize legality and authoritative transitions in the engine and ruleset. Reuse the dispatcher and registration lifecycle, make timing and priority explicit, and resolve effects through the shared stack and effect machinery.
- Keep rules out of CLI rendering and CPU policy. The bundled bots receive a seat's `Observation`, while diagnostics and replay keep privileged state. Preserve the roadmap's viewer boundary and keep private information out of player-visible observations.
- Preserve single-location physical card conservation, seeded RNG, stable ordering of commands and events, replay consistency, and bounded runs. Use deterministic counters for runtime identity. Keep UUIDs, wall-clock decisions, uncontrolled randomness, and unordered iteration out of gameplay. Investigate seeded changes in commands, winners, traces, or final state.

## Implementation and verification

- Trace the production path and its producers, consumers, and tests. Plan the smallest complete change, implement incrementally, and fix merge blockers revealed by tests or diff review.
- Use real YAML fixtures where practical and cover behavior through `setup_game()`, `Game.get_legal_actions()`, and `Game.step()`. Add focused unit, integration, public-command acceptance, invalid-command, failure-path, replay, and conservation coverage as the change warrants. Preserve legitimate regression tests.
- Use Python 3.12. Install with `python -m pip install -e ".[dev]"`. During iteration, run focused tests when needed to verify changed behavior or investigate a regression. Batch full pytest and applicable engineering checks for a coherent candidate ready for delivery or on explicit request. Count the engineering runner's pytest coverage pass as the full suite. Run `python -m foursouls.diagnostics --output diagnostic-report` and `python -m foursouls.diagnostics --panel scoring --output scoring-report` at that same checkpoint for gameplay or simulation candidates. Keep the fixed panel at seeds 0–19, two seats, the `mixed-edition-demo` profile at 0¢, combat policy, and a 4,000-command cap. Review errors, caps, conservation, and replay evidence. Use `python -m foursouls.cli` when the interactive path is relevant.
- Review the complete diff and update the existing roadmap, implementation status, effect inventory, or changelog where warranted. Mark milestones complete only after their exit criteria are met. Report executed checks, local versus CI results, deviations, and unverified steps.
- Apply [CODE_REVIEW.md](CODE_REVIEW.md) to code reviews and run the relevant [engineering checks](CODE_QUALITY.md#reproduce-and-verify). Record the disposition of critical findings and explain any proposed change to the quality ratchet in the PR.

## Git and review

- Work on a dedicated branch, reusing a relevant branch or PR where appropriate. Respect managed branch and commit workflows, preserve unrelated changes, and prefer small coherent commits. Keep generated diagnostics out of commits. Never push directly to `main` or merge without explicit user authorization.
