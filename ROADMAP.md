# Delivery roadmap

This file is the only source for priorities, status and execution order. It replaced the sprint-by-sprint roadmap on 21 December 2026 by maintainer decision. The [previous version][prev] keeps the full history, and [Historical milestone traceability](#historical-milestone-traceability) maps each old section to its new place.

**To pick work:** take the first open task under [NOW](#now) whose prerequisites pass on current `main`. Read [Maintenance and agent handoff](#roadmap-maintenance-and-agent-handoff) before editing anything.

| Document | Owns |
|---|---|
| ROADMAP.md | Strategy, priorities, dependencies, acceptance and status |
| [IMPL_STATUS.md](IMPL_STATUS.md) | Architecture, [shared execution contracts](IMPL_STATUS.md#shared-execution-contracts), declared rules interpretations and implementation evidence |
| [EFFECT_INVENTORY.md](EFFECT_INVENTORY.md) | Capabilities, card wiring, [design routing](EFFECT_INVENTORY.md#base-game-v2-delivery-routing), [missing capabilities](EFFECT_INVENTORY.md#remaining-designs-by-missing-capability) and certification evidence |
| [docs/PYTEST_CICD_ROADMAP.md](docs/PYTEST_CICD_ROADMAP.md) | Pytest and packaging procedures, benchmarks and past CI decisions |
| [CODE_QUALITY.md](CODE_QUALITY.md) | Quality checks, ratchet and measured debt |
| [BASE_GAME_V2_AUDIT.md](BASE_GAME_V2_AUDIT.md) | Immutable card audit at the Sprint 14 baseline |

## Product vision and engineering goals

The project asks one question: can gameplay and statistics show that some cards give a measurable advantage? Answering it needs a rules-faithful engine, reproducible games, bots that actually use the cards, and a controlled comparison.

Two delivery tracks run in parallel, supported by a third:

- **Track A. Reproducible simulation and research.** Identify a game configuration, replay it, find where two runs diverge, then compare cards under a stated protocol.
- **Track B. Rules fidelity and Base Game V2.** Deliver correct mechanics and verified cards until the 287 designs are closed.
- **Track C. Engineering quality.** Testing, CI/CD and packaging that keep both tracks trustworthy.

Tracks A and B meet at the certified Base V2 profile. The first experiments do not wait for the full catalog, a graphical client or strong bots. An experiment states which profile it used, because mixing editions without saying so makes a result impossible to interpret.

## Current verified baseline

Measured on 21 December 2026 at [`d594306`](https://github.com/alepiaz/FourSouls/commit/d594306d673b98e6244fca9a09bcd732e187e634), the merge of [PR #100](https://github.com/alepiaz/FourSouls/pull/100). The replay and the fixed panel were repeated with the same results at [`c4abc65`](https://github.com/alepiaz/FourSouls/commit/c4abc652c4d99e8ba67e709599991a67147fa73d), whose code is identical. The panel still gives them after [#111](https://github.com/alepiaz/FourSouls/pull/111), [#112](https://github.com/alepiaz/FourSouls/pull/112), [#113](https://github.com/alepiaz/FourSouls/pull/113) and the scoring policy. Update this table when a merged PR changes it.

| Area | Evidence |
|---|---|
| Tests | 1,819 passed, on Python 3.12, with the scoring policy. Its PR holds the CI runs. The base, `f9fc43f`, had 1,752. |
| Fixed panel | Seeds 0–19, two seats, combat policy, `mixed-edition-demo` at 0¢, 4,000-command cap. 20 wins (P1 8, P2 12), 49,563 commands, zero ties, caps, errors and replay divergences, conservation on. |
| Panel digest | `4f3609406c223960214c48b2996c508ed2fcbdeb571d4a5ad33000349c341d26`, the SHA-256 of the compact JSON list of `[seed, commands, trace_sha256, final_sha256]` rows from `report.json`. |
| Expected panel | [fixed_panel.json](foursouls/data/fixed_panel.json) holds the commands, winner and digests of each seed. The panel command compares every full fixed panel with it, so CI fails when a game changes and nobody declared it. |
| Panel coverage | 45,216 of 49,563 commands (91.2%) are PASS. The rest are attacks, target choices, revealed-monster placement and end of turn. **No command buys, activates or plays loot**, so the panel proves repeatability on that path and says nothing about card strength. The [second panel](#engineering-quality--second-panel-with-the-scoring-bot) will cover the other paths. |
| Batch runs | 100 games of master seed 0 with the combat bot on both seats: 85 wins, 15 caps, no ties or errors. With a higher cap those 15 also end in a win. Peak memory is 44 MiB and does not grow with the number of games. The speed is about 1,400 commands per second. [Totals, digest, cause and measurements](IMPL_STATUS.md#r1813-and-r186-batch-runs)<br>With the scoring bot on both seats, the same 100 seeds all end in a win, with 803 purchases, 3,447 item activations and 3,060 loot plays. [Totals and limits](IMPL_STATUS.md#r19-scoring-policy) |
| Replay | [`foursouls/scenario.py`](foursouls/scenario.py) captures and replays a profile chosen by ID. It rejects an unknown profile and reports the first mismatching boundary. The suite replays [demo-v1.json](tests/unit/fixtures/demo-v1.json), 60 commands of seed 0 captured at `c4abc65`, with `final_state` `a52d13175f217390b35eed59511344a5972600f532146ce54a8d3432c9606e0f`. A mismatch needs an explanation from the commits in between before anyone captures again. The fixture names hidden cards, so do not present it as player-visible data. |
| Playable game | Two or more seats play the seeded CLI demo to four souls through seat-specific views. New games start at 3¢, with `mixed-edition-demo-3c`. The four CPU policies receive an `Observation`, not the mutable `Game`. Demo decks are hand-built and mix editions. |
| Catalog scope | 370 audit rows and 287 distinct designs. 241 have a delivery destination and 46 do not. 20 representative IDs are provisional, and 53 more copies are needed to reach 340 physical entries. |
| Certification | The maintainer has certified 51 designs by name, listed in the [inventory](EFFECT_INVENTORY.md#what-the-numbers-measure). R26 still has to reconcile that count with the audit IDs, so publish no completion percentage. |

**Changing the panel.** A candidate that changes the panel on purpose updates the expected values in the same PR and explains the change. Never update them only to pass. [How to update them](IMPL_STATUS.md#expected-values-of-the-fixed-panel)

## Delivery principles

1. **One contract, one owner.** Extend the [shared execution contracts](IMPL_STATUS.md#shared-execution-contracts). Do not add a second zone engine, event path, observation API or legality check.
2. **Engine first, presentation last.** Rules stay in the engine and rulesets. The CLI, bots and any client use the same viewer and the same offered commands.
3. **Real path before credit.** Keep four states apart: a primitive exists, a card is wired, public-command tests pass, the maintainer has certified the design. A shared name does not identify a design. Use the `b2-…` ID.
4. **Never mix a rules change with a parity refactor** in one candidate. The refactor proves identical traces, and the rules change explains its deltas.
5. **Serialize shared surfaces.** Run one candidate at a time on setup, the stack, or [effects.py](foursouls/rulesets/common/effects.py), and verify again on the updated base. Independent lanes may overlap.
6. **Add an abstraction on its second use.** Pick the smallest set of capabilities that closes a real design.
7. **IDs are ownership keys, not a schedule.** Milestone IDs keep their original meaning. New IDs, reordering and wider scope need the maintainer.

Complexity is relative: **S** is one local path, **M** several modules under an existing contract, **L** several timing windows or consumers, **XL** a line that must be split before it starts.

## NOW

This section holds open work only, in order. Finished tasks move to [Historical milestone traceability](#historical-milestone-traceability).

### Engineering quality — Mutation targets

**Status:** ready · **Track:** C · **Complexity:** M

In NOW since 23 December 2026, as the first NEXT task whose prerequisites pass.

| Field | Content |
|---|---|
| Outcome | [mutation_review.py](scripts/mutation_review.py) runs again and gives usable evidence. |
| Priority | Mutation evidence is unavailable today. The task has no milestone ID and belongs to the security and test-quality slice of the engineering checkpoint. |
| Current state | 7 of 26 targets do not match their source exactly once at `d594306`, and still on 23 December 2026. No match: `reverse_hit`, `wrong_reward` and `lose_dead_monster` in combat.py, `expose_private_pile` in observation.py, `collapse_physical_copies` in menus.py, `skip_live_target_check` in ability_engine.py. Two matches: `bind_group_at_placement` in monsters.yaml. |
| Prerequisites | The touched source files are not changing in another open candidate. |
| Scope | Restore the seven targets and keep the defect each one was written to simulate. Do not loosen [quality-baseline.json](scripts/quality-baseline.json). |
| Acceptance | 26 unique matches, a green unmodified control, every mutant classified, and critical survivors investigated. An infrastructure failure does not count as a detection. |
| Verify | `python scripts/mutation_review.py` in an isolated copy. |
| Parallel work | Yes. It does not block diagnosis or independent tests, but do not cite mutation results until it is fixed. |
| Evidence | The mutation report for all 26 targets. |

A green Engineering quality workflow does not cover this check. It runs separately.

## NEXT

Tasks are in order, as approved by the maintainer on 23 December 2026: quality and playable work first, then the path to the first comparison, then rooms. R28.1–R28.3 joined the order on the same day, with the maintainer's approval of R28. The last two sections, R26 and the residual card families, are continuous lanes. They run in parallel, so they never hold back a task above them and do not wait for one.

### CI 2b and 5c — Fixture scope and suite timing

| Field | Content |
|---|---|
| Outcome | Two old CI questions are closed with evidence from the current suite. |
| Priority | Joined into one task by maintainer decision on 23 December 2026. |
| Prerequisites | None. |
| Scope of 2b | Step 2a shares one two-player fixture. Run the affected unit files alone, together and in reverse order, and confirm that each test gets its own state and RNG. If current scopes suffice, close 2b without a code change. [Procedure](docs/PYTEST_CICD_ROADMAP.md#2-fixture-e-isolamento) |
| Scope of 5c | Decisions 4b and 5c rest on a suite of 1,050 cases that took 3–4 s. At `d594306` the CI pytest step took 23 s for 1,622 cases. Start the existing manual xdist workflow and record the serial, parallel and install times. |
| Non-goals | Changing decisions 4b and 5c. They stand until the maintainer changes them. |
| Acceptance | The technical reference has the evidence for 2b, the new times, and a proposal to keep or reopen 5c. |
| Verify | The runs named above, and working links. |
| Complexity and evidence | S. One documentation PR. |

### CI 6a and CI 6c — Verified package artifact

| Field | Content |
|---|---|
| Outcome | The built wheel works outside the repository, and CI keeps the exact file it tested. |
| Priority | First structural CI work. The checkout can hide files missing from the wheel. |
| Prerequisites | None for 6a. 6c needs 6a. |
| Scope of 6a | Build a wheel from the candidate SHA, install it in a clean environment and run from outside the checkout. |
| Scope of 6c | Upload the same wheel from the job that tested it. |
| Non-goals | The `src/` layout (6b), and any external publication, which needs a separate decision. |
| Acceptance of 6a | `foursouls` and `agents` are imported from the installation. The CLI starts, and the demo loads its YAML from the wheel. The job fails if an import falls back to the repository. |
| Acceptance of 6c | The hash after download equals the tested hash. The flow repeats on `main` after merge, and again after 6b if that happens. |
| Verify | The new job on the PR SHA and on `main`. Compare the fixed panel, because packaging changes how the game loads data. |
| Risks | `pythonpath = ["."]` can hide a broken package if the smoke run starts inside the checkout. |
| Complexity and evidence | M for 6a, S for 6c. Job logs and artifact hashes. |

### R17 — Bot seats in the CLI

| Field | Content |
|---|---|
| Outcome | One person can play a full CLI game against bots, without waiting for the graphical client. |
| Priority | Approved by the maintainer on 23 December 2026, ahead of the pilot. Today every CLI seat is human. |
| Prerequisites | Met. It needs only the R17 viewer and the bots in `agents/`, including the [scoring bot](IMPL_STATUS.md#r19-scoring-policy). |
| Scope | At setup, choose human or bot for each seat, and which bot. A bot seat acts from its own `Observation` and offered commands. The terminal shows what it did, without a handoff. |
| Non-goals | Stronger bots, difficulty labels, pacing, table talk and undo. |
| Acceptance | A game with one human and one bot goes from setup to victory, and so does one with four seats. The human sees no hidden card of a bot. No handoff appears for a bot seat. A game with only human seats is unchanged. |
| Verify | `python -m pytest tests/acceptance/test_viewer_cli.py`, new tests for mixed tables, and a manual game. |
| Risks | With three or more seats a demo game may never end. The decks hold nine souls, so all of them can be taken [while nobody has four](IMPL_STATUS.md#r19-scoring-policy). |
| Complexity and evidence | S to M. PR with a scripted full game. |

### R17.3 — Damage targets and decision prompts

| Field | Content |
|---|---|
| Outcome | A player can read who a waiting ability will damage, and what a pending choice asks. |
| Priority | Approved by the maintainer on 23 December 2026, before the prototype, which needs both. |
| Prerequisites | Met. |
| Current state | `StackView` does not say who an ability damage entry will hit, so the entries of one Blank Rune look alike. `DecisionView` carries a stage and a kind, but no readable prompt and no limits. |
| Scope | Add both to the seat's `Observation`, and show them in the CLI. |
| Non-goals | Rules changes, new commands, a graphical client and the other R17.3 [follow-ups](#open-follow-ups). |
| Acceptance | The entries of one Blank Rune name different targets. Every kind of decision has a prompt and says how many choices it allows and whether it can be declined. A prompt never reveals a hidden card to another seat. Commands, events and digests do not change. |
| Verify | `python -m pytest tests/acceptance/test_viewer_cli.py`, new tests for each decision kind, and the unchanged fixed panel. |
| Complexity and evidence | S. One PR. |

### R27.1 — Graphical interaction prototype

| Field | Content |
|---|---|
| Outcome | One clickable scene shows which GUI technology to use and whether the table layout works. |
| Priority | Requested by the maintainer on 22 December 2026, and moved ahead of the pilot on 23 December 2026. |
| Prerequisites | Still needed: the [damage targets and decision prompts](#r173--damage-targets-and-decision-prompts). The R17 viewer and the current demo are enough for the rest. The alpha still waits for a stable profile. |
| Reference | [Four Online Souls](https://fouronlinesouls.net/), build `app.8IYTa3tA.js`, the same build as our [study](docs/research/four-online-souls/README.md). Borrow layout and interaction ideas only. Its engine licence and artwork rights are unknown, so copy no code, images or fonts. |
| Scope | Compare PySide6, pygame-ce and a local web page in writing first. In the web option the Python engine runs on the player's machine and the browser only draws. Then build the same two-seat scene in the best two at most. The scene shows one `Observation` and submits offered actions: pass, play a loot card with a target, declare an attack, answer one decision. |
| Non-goals | A full game, official artwork in the repository, animation, and online play. A local page does not bring online multiplayer into scope. |
| Deliverables | A comparison table, a recommendation for the maintainer's choice, and the chosen scene as the start of R27.1. Discard the other one, if there is one. |
| Acceptance: comparison | Each of the three options is scored on interaction, portability, testability and packaging, with the evidence for each score. An option left out of the prototypes has a stated reason. |
| Acceptance: boundary | The scene reads only its seat's `Observation` and submits only an offered action. An action chosen on an older view is rejected and the view refreshes. States that differ only in secrets draw the same scene. |
| Acceptance: web option | If the web page is built, the server listens on the loopback address only, rejects requests from other origins and binds each session to its seat. |
| Acceptance: access | The whole scene works from the keyboard, and every icon has a readable name. The reference [lacks those names](docs/research/four-online-souls/UX_ANALYSIS.md). |
| Verify | `python -m pytest tests/acceptance/test_viewer_cli.py`, new tests for the boundary, and an installation without GUI dependencies that still starts the CLI. |
| Risks | The reference looks finished, so it is easy to copy its rules shortcuts as well. The table below separates the two. |
| Complexity and evidence | M. PR with the comparison and the maintainer's decision. |

**What to take from the reference.** Observed on the live site, its own screenshots and its public client on 22 December 2026.

| In the reference | Here |
|---|---|
| Opponents at the top, shared board in the centre, own items and hand at the bottom. The board edge takes the active player's colour. | Same layout for two to four seats, with space for a room slot when the game uses rooms. Also name the active player, the priority holder and the acting seat in text. |
| The stack is always visible, with one sentence per entry and the resolve button below it. A side strip keeps what already resolved. | Same. Build the sentences from the typed stack entry, never from card text. |
| **Resolve** advances the table. Players talk to each other, and priority is not managed. | **Changed.** The button passes priority for its own seat and says so. The entry resolves only when every seat has passed. The [all-human shortcut](#r171-and-r172--all-human-table-options) stays separate. |
| Fixed keys for resolve, end turn, purchase, attack, confirm and cancel. Digits appear only on the cards that can be chosen now. | Same idea, with our own keys. |
| Unavailable actions stay visible in grey, and a tooltip gives the reason. | Grey means the engine offers no such action. Show a reason only if the engine supplies one. The client never works it out. |
| A choice can be made on the board or from a list, with the number selected and the limits. | Same, driven by the pending decision. |
| Rollback, cheat tools, coin gifts and emotes. | Not in the alpha. Undo stays under R17.2 and scenario tools under R27.9. |

**Viewer gaps.** The scene needs two things that the view does not give yet. They are now [their own task](#r173--damage-targets-and-decision-prompts), so the CLI gains them too.

### Engineering quality — Second panel with the scoring bot

| Field | Content |
|---|---|
| Outcome | CI fails when a change moves a seeded game that buys, uses items or plays loot. |
| Priority | Approved by the maintainer on 23 December 2026, before the [purchase declaration](#rules-correction--purchase-declaration), which changes buying. It has no milestone ID, like the expected values of the first panel. |
| Prerequisites | Met: the [scoring bot](IMPL_STATUS.md#r19-scoring-policy) and the [expected values](IMPL_STATUS.md#expected-values-of-the-fixed-panel) of the fixed panel. |
| Current state | The fixed panel plays with the combat bot, which never buys, uses items or plays loot. |
| Scope | A small set of seeded games with the scoring bot on both seats, with expected values in the repository and a comparison in CI. Choose the seeds, profile and cap from measurements, and state how much time they add to CI. Reuse the code of the fixed panel. |
| Non-goals | Any change to the fixed panel or its values, a stronger bot, and the larger panel in [LATER](#r1845-and-r1945--performance-and-variants). |
| Acceptance | The games contain purchases, item activations and loot plays. A deliberate defect in each of the three makes the command fail and name the first seed that changed. The two repetitions match. |
| Verify | New diagnostics tests, both panels, and the CI run. |
| Risks | A change to the bot's prices also moves this panel. The PR that changes them explains it and updates the values, as for the fixed panel. R28 adds policies beside `scoring` and does not change it. |
| Complexity and evidence | S to M. One PR. |

### Rules correction — Purchase declaration

| Field | Content |
|---|---|
| Outcome | A purchase follows the rulebook, so the pilot counts the cards that players can really obtain. |
| Priority | Taken out of the other rules corrections by maintainer decision on 23 December 2026, because the pilot measures purchases. Owner: R23.4. |
| Prerequisites | None in the engine. The [second panel](#engineering-quality--second-panel-with-the-scoring-bot) comes first, so that the change in buying is visible. |
| Scope | Declare a purchase, let players respond, then choose a shop item or the unseen top card of the treasure deck, check the cost and pay. [Purchasing](https://foursouls.com/rules/extended-rulebook/) in the rulebook. |
| Non-goals | New cards and new cost modifiers. |
| Acceptance | Public-command tests cover both choices, a response, a cost that can no longer be paid, an empty treasure deck, and the wrong actor. The top card stays hidden until it is bought. Steamy Sale!'s shop-only discount does not apply to the deck. |
| Verify | The new tests, then the [delivery checks](#definition-of-done). The fixed panel buys nothing, so it should not change. The second panel buys, so explain what moves in it. |
| Risks | It adds a command and a window, so the bots and the CLI menus change with it. |
| Complexity and evidence | M. One PR. |

### R19 — Exposure pilot

| Field | Content |
|---|---|
| Outcome | A measure of how often a chosen card is offered, obtained and used. |
| Prerequisites | Met: the [batch runs](IMPL_STATUS.md#r1813-and-r186-batch-runs) and the [scoring policy](IMPL_STATUS.md#r19-scoring-policy). Still needed: the [purchase declaration](#rules-correction--purchase-declaration). |
| Current state | Batch files count commands by kind, not by card. A trace keeps the chosen command and not the other offers. So no output gives these numbers today. |
| Scope | First record, for each card, how often it was offered, obtained and used. This was added by maintainer decision on 23 December 2026. Then run on `mixed-edition-demo-3c`, because the starting balance affects purchases. The pilot tests the method and says nothing about the strength of a card in the real game. |
| Stop rule | **If the pilot shows no exposure, no effect can be estimated.** Stop the analysis and fix the policy or the scenario. |
| Acceptance | The protocol says when a card counts as offered, obtained and used. For purchases, item activations and loot plays, the counts by card add up to the counts by kind. Recording changes no command, event or digest. |
| Verify | A second run reproduces the counts. |
| Complexity and evidence | M. PR with the record, the protocol and the counts. |

### R28.1 — Table facts in the view

| Field | Content |
|---|---|
| Outcome | A seat's `Observation` holds every public fact that decides what can happen next. |
| Priority | Approved by the maintainer with R28 on 23 December 2026, after the exposure pilot. The card reader and the look-ahead need these facts. |
| Prerequisites | The [purchase declaration](#rules-correction--purchase-declaration), which changes the purchase facts. |
| Current state | The view lacks the turn allowances, the abilities already used, queued extra and skipped turns, and the order in which cards entered play. It gives the cost of an ability with its own ID only as text. |
| Scope | Add those facts as typed fields, and give those costs and effects as data. |
| Non-goals | Deck lists, a new bot, and any change to what a card does. |
| Acceptance | A public-command test shows each fact before and after it changes. Two games that differ only in hidden cards still give equal views. The CLI text, both panels and the reference batches do not change. |
| Verify | The new tests, both panels, and the reference batches of the [scoring policy](IMPL_STATUS.md#r19-scoring-policy). |
| Risks | The CLI prints the same card text that the bots read. |
| Complexity and evidence | S to M. One PR. |

### R28.2 — Card reader

| Field | Content |
|---|---|
| Outcome | A `reader` policy that knows what a card gives to or takes from each player in the current position. |
| Priority | Approved by the maintainer with R28. Correct reading is the requirement. Strength only has to be no worse. |
| Prerequisites | [R28.1](#r281--table-facts-in-the-view). The per-card record of the [exposure pilot](#r19--exposure-pilot) shows which cards the bot never uses. |
| Current state | The scoring bot prices 8 of 43 effect types and ignores monster abilities. It attacked Carrion Queen in 34 of 36 sampled positions, where the engine gives a 5% chance to win. |
| Scope | Read each effect by type into outcomes. Each outcome has a chance, a time, and the change for every seat in cents, loot, items, souls, HP and death. Cover the immediate effects of the demo profiles, monster abilities in fights, rerolls, shields and the choice of a player. Value every outcome with one position value, which counts how close each seat is to winning. List each effect that is not read, with its reason. |
| Non-goals | Any change to `scoring`, which stays the yardstick. Votes, a price for each shop item, and legality, which stays in the engine. |
| Acceptance: agreement | For each effect read, the outcomes match the engine for every die face and every seat, with two and three seats. For each monster ability read, the chance to win is within 3 points of 1,600 seeded engine fights. CI runs a smaller fixed sample. |
| Acceptance: coverage | A test fails when a registered card is neither read nor listed as unread. |
| Acceptance: strength | In 1,000 paired games against `scoring` on `mixed-edition-demo-3c`, with new seeds, the lower end of the 95% interval is above 47%. |
| Verify | The new tests, the published duel, both panels and the reference batches, which do not change. |
| Risks | The reader is a second model of the rules. The agreement tests catch a difference. In a prototype it won 55.5% ± 3.6 on the demo, but 46.8% ± 5.1 with every registered card, most of them unread. |
| Complexity and evidence | M to L. One PR with the duel and the list of unread effects. |

### R28.3 — Look-ahead on imagined games

| Field | Content |
|---|---|
| Outcome | A `lookahead` policy that tries its moves to the end of its turn before it chooses. |
| Priority | Approved by the maintainer with R28, right after the reader. The first comparison does not wait for it. |
| Prerequisites | [R28.2](#r282--card-reader). |
| Scope | Build a playable game from one `Observation`, beside the engine. Visible cards keep their place, and so do hidden cards that the seat has looked at. The policy's own RNG draws the others from the designs seen in this game, and also from the registered designs while fewer than four cards of that kind are visible. On the seat's own turn with an empty stack, try each different offer on the same imagined games. The reader plays every seat there and makes all other choices. |
| Limits | Counted in games and commands, never in seconds: 4 games for each offer, 200 commands for each game, 64 games for each decision. |
| Deck lists | A second policy may know which cards the decks contain, for the highest difficulty level. An optional field of the view carries the list and is empty for every other seat. It never shows order or hands. |
| Non-goals | Choices with something on the stack, the turn of a rival, reinforcement learning, and a copy of the real game. |
| Acceptance: fidelity | With the true hidden cards restored by the test, the imagined game makes the same offers and continues identically for 80 commands, on the demo and on a test deck with every registered card. |
| Acceptance: secrecy | Two games that differ only in hidden cards give the same choice. The same seeds give the same game. |
| Acceptance: strength | In 500 paired games against `reader`, with new seeds, the lower end of the 95% interval is above 50%. If not, do not deliver the policy, and record the result. This is an exception to the rule that bot strength is not a gate, and it covers this task only. |
| Verify | The new tests, the published duels with time for each game, and both panels, which do not change. |
| Risks | Games are much slower: in a prototype, about 16 seconds of processor time with one look-ahead seat against 1.4 without. Each new zone or turn fact must join the imagined game, and the fidelity test shows when one is missing. |
| Complexity and evidence | L. One PR. Prototype: 64.0% ± 6.5 against the reader prototype in 200 games. |

### R18.1–3 + R18.6 — Failure injection and generated sequences

| Field | Content |
|---|---|
| Outcome | Batch runs stay trustworthy when a game fails, and tests reach states that no bot reaches. |
| Priority | Split from the batch runs by maintainer decision on 22 December 2026. The pilot does not wait for it. The 500-game comparison does. |
| Prerequisites | Met: the [batch runs](IMPL_STATUS.md#r1813-and-r186-batch-runs). |
| Scope | A small seeded generator of bounded command sequences that checks invariants beyond what a bot reaches, the failure cases below, and a higher command cap for batch runs. |
| Non-goals | Engine corrections. A defect found here gets its own candidate. |
| Acceptance: generated sequences | They check conservation, stale targets and subscriptions, priority and actor validity, once-only outcomes and progress. A failure saves its seed and commands so it can be replayed. |
| Higher cap | Added by maintainer decision on 23 December 2026. Batch runs and replay refuse more than 4,000 commands, so the comparison could not test its cap. With a higher cap, the 15 capped games of the [reference batch](IMPL_STATUS.md#r1813-and-r186-batch-runs) end and their traces replay. The fixed panel and the default cap stay at 4,000. |
| Failure cases | Inject a stall, an illegal command, a logical timeout and an altered trace. Classify referee no-progress as an engine error, and separate the observed reason from its diagnosis. Replay a selected failure without running the policy again. |
| Verify | New generator and failure tests, and the fixed panel. |
| Complexity and evidence | M. PR with the injected failures and one replayed generated failure. |

### Rules corrections before the first comparison

| Field | Content |
|---|---|
| Outcome | The engine follows the rulebook in the known places where it does not, so a comparison measures the real game. |
| Priority | Scheduled by maintainer decision on 22 December 2026. Before, these items had no place in the order. |
| Prerequisites | None in the engine. Each correction needs its rule citation, and a ruling where the text is unclear. |
| Scope | The rows marked **Rules change** in [Open follow-ups](#open-follow-ups), under their original owners, except the [purchase declaration](#rules-correction--purchase-declaration), which comes before the pilot. Proposed order: end-of-turn discard chosen by the player, a fair choice of the first player, actions between a death trigger and its rewards, the game as damage source, the player-count filter at setup, the mandatory extra attack, and Bony. The [coverage check](#rulebook-coverage-check) may add more. |
| Non-goals | New cards, and parity refactors in the same candidate. |
| Acceptance | Each correction has a public-command test that failed before it, covers the wrong actor and an invalid choice, and explains every seeded change in the panel. Recapture the replay baseline only with that explanation. |
| Verify | The new tests, then the [delivery checks](#definition-of-done). |
| Risks | They touch the stack, setup and turn end, which are shared surfaces. Run one at a time. |
| Complexity and evidence | L as a line. One candidate for each correction. |

### Rulebook coverage check

| Field | Content |
|---|---|
| Outcome | A current list of where the engine differs from the rulebook, so the comparison states its limits. |
| Priority | Approved by the maintainer on 23 December 2026. The known differences come from single reviews. The only [rule-by-rule list](IMPL_STATUS.md#historical-rule-by-rule-assessment) predates most of the engine. |
| Prerequisites | None. It can start at any time and must end before the first comparison. |
| Scope | Check each rule of the [extended rulebook](https://foursouls.com/rules/extended-rulebook/) against code and tests. Mark it as followed, different, or not needed by any registered card. Replace the historical list with the result. |
| Non-goals | Engine corrections, solitaire and co-op rules, and other expansions. |
| Acceptance | Each rule has a citation and a test or code link. Each difference has an owner in [Open follow-ups](#open-follow-ups) or a stated reason to accept it. The maintainer decides which ones block the comparison. |
| Verify | Working links and anchors. |
| Complexity and evidence | M. Documentation PR. |

### R19 — Comparison profile

| Field | Content |
|---|---|
| Outcome | A versioned profile of certified cards from one edition, which the `reader` policy can play. |
| Priority | Approved by the maintainer on 23 December 2026. The comparison needs this profile, and no task built it. |
| Prerequisites | Met for the list. The [game profiles](IMPL_STATUS.md#r234-and-r18-game-profiles) exist. Each card also needs its certification, and the check of the bot needs the per-card record of the [exposure pilot](#r19--exposure-pilot) and the [card reader](#r282--card-reader). |
| Current state | The demo mixes editions and has three treasure designs. The certified designs are Trinkets, curses, monsters, events and treasures. No coin, bomb or other basic loot is certified, and no character. |
| Scope | Propose the exact list of cards and copies, and wait for the maintainer's approval. Certify the designs that are missing, under the rules of [R26](#r26--next-base-game-v2-increments). Check the list against the unread effects of [R28.2](#r282--card-reader), including monster abilities. Each package adds the readings that its cards need, with their agreement tests. |
| Non-goals | The full Base V2 catalog, a change to the default demo, and bot strength as a requirement. |
| Acceptance | The maintainer has approved the list, and every design in it is certified. Whole seeded games end without errors and replay. The per-card record of the [exposure pilot](#r19--exposure-pilot) shows which cards are used, and each card that never is has a stated reason. |
| Verify | The certification evidence, a seeded batch on the profile, and both panels. |
| Risks | The missing certifications may be the largest part of the work. New readings change `reader` only, so the second panel does not move. |
| Complexity and evidence | M to L. The approved list, then one PR for each package. |

### R19.1–3 + R19.6 — First controlled comparison

| Field | Content |
|---|---|
| Outcome | One reproducible 500-game comparison with stated uncertainty. |
| Priority | First direct attempt at the project's question. |
| Prerequisites | The exposure pilot, the failure cases of the batch runs, the [rules corrections](#rules-corrections-before-the-first-comparison), the [coverage check](#rulebook-coverage-check) and the [comparison profile](#r19--comparison-profile). |
| Profile | Not the mixed-edition demo. Use the comparison profile, which is closer to the real game. It is labelled as partial until [Base V2 closes](#r26--base-game-v2-closure). |
| Scope | Run paired seeds with reversed seats. Fix the intervention, comparator, legal profile, policy, outcome and estimand before running. If [R28.3](#r283--look-ahead-on-imagined-games) is merged, the protocol may repeat the comparison with `lookahead` as a second policy. |
| Non-goals | Reinforcement learning, bot strength as a release gate, and general claims about a card. |
| Acceptance | Publish the protocol, wins, losses, ties, caps and errors, the seat split, uncertainty per pair, and sensitivity to caps and errors. A second run reproduces the totals. The old plan's 55% target stays an experiment, not a pass mark. |
| Risks | Ownership follows from winning as much as it causes it, so correlation is not evidence of strength. Paired seeds reduce variance but do not match later draws once commands differ. Comparing two bots is a different question from comparing a card. |
| Verify | Rerun the published protocol from its revision, profile, seeds and policies. |
| Complexity and evidence | M. Versioned protocol and aggregates. |

### R22.2 and R22.5 — Room deck and first room cards

| Field | Content |
|---|---|
| Outcome | A game can use the optional room deck, and a first set of room cards works end to end. |
| Priority | Brought into scope by the maintainer on 22 December 2026. It follows the game profiles, because a profile must say whether a game uses rooms. It does not block Base V2. |
| Prerequisites | Met for R22.2: the game profiles are delivered. R22.5 needs R22.2. |
| Source | [Setup, Room Cards and The End Phase](https://foursouls.com/rules/extended-rulebook/#setup) in the rulebook. The official card search lists 68 current room cards, 61 of them from Requiem (22 December 2026). |
| Scope of R22.2 | A fourth deck with its discard, and one room slot filled at setup. The topmost room is public, in play and controlled by the game. The slot refills like the other slots. Only the active player may activate a room, and "you" on a room means the active player. After the hand limit in the end phase, if a monster died that turn, the active player may discard a room. |
| Scope of R22.5 | A small first pack with at least one static, one triggered and one activated room. Candidates to check: Blessing of Greed, Samson's Blessing and Slot Machine. The [R26 selection rule](#r26--next-base-game-v2-increments) applies, and the maintainer chooses before coding. |
| Non-goals | Rooms that can be attacked (Gus, Daily Run), player-against-player rooms (Battle Royale), other expansion cards, and the solitaire and co-op rules. The default demo stays without rooms. |
| Deliverables | A room definition and loader, the deck, discard and slot, the end-phase choice, the room area in the seat's view and in the CLI, and an inventory section for rooms that is separate from the 287 designs. |
| Acceptance: off | With no room deck, setup, commands, events, digests and the fixed panel match the parent for every seed. |
| Acceptance: on | Every room is in one place and replay matches. A non-active seat cannot activate a room, and a rejected command changes nothing. The end-phase choice appears only after a monster died, belongs to the active player and can be declined. The slot refills once, and an empty deck recycles its discard. |
| Acceptance: other cards | Cards that name each deck or let a player choose a deck, such as Potato Peeler, Sack Head and XII. The Hanged Man, include the room deck only when the game uses it. |
| Verify | New public-command tests at two and four seats, `python -m pytest tests/acceptance/test_deck_recycling.py tests/unit/test_scenario.py`, then the [delivery checks](#definition-of-done). |
| Risks | It touches setup, zones and the end phase, which are shared surfaces, so run it alone on them. The end-phase choice sits next to the hand-limit choice that is still an [open follow-up](#open-follow-ups). |
| Complexity and evidence | L for R22.2, S to L for each pack. One PR for the deck, then one for each pack. |

### R26 — Next Base Game V2 increments

| Field | Content |
|---|---|
| Outcome | More certified designs, each closed end to end. |
| Priority | Continuous lane on track B, in parallel with the numbered tasks. Chest identity and group damage are delivered, so neither blocks a design. |
| Prerequisites | All other requirements of the chosen design are proven in code. The identity check used for the two [Chest printings](EFFECT_INVENTORY.md#r26-chest-variants) applies to every card, including the [46 designs without a destination](EFFECT_INVENTORY.md#base-game-v2-delivery-routing). |
| Selection rule | Count only designs whose other conditions are all met. On a tie, prefer the higher correctness risk, then a second user of the same capability, then the smaller surface. Propose the smallest coherent set and wait for the maintainer's choice before coding. |
| Non-goals | Default demo changes, a language that can express every card, and designs whose other needs are missing. |
| Deliverables | YAML definitions, the smallest shared primitive, public acceptance, and updated inventory rows. |
| Acceptance | One card end to end per capability, with costs, response, cancellation and an invalid case. Test a second consumer before claiming reuse. |
| Complexity | XL as a line. Each package is S to L. |
| Verify | The card's public acceptance file, then the [delivery checks](#definition-of-done). |
| Evidence | Certification decision and what it does not cover, recorded in the PR that registers the card. |

**Capability order.** Checked against the [maps](EFFECT_INVENTORY.md#remaining-designs-by-missing-capability) at `d594306`. PR #100 shipped the gain or loss of cents by one player and closed Curse of Greed. A capability not listed here follows the selection rule. That covers the single missing parts of Mom's Dead Hand, The Polaroid and There's Options, and the mandatory extra attack of Conquest, Envy and Portal, which stays under R23.4.

1. **A controller destination for `transfer_item`**, for Pay To Play and Contract From Below. The effect requires two bound targets today. Test control, the exact copy, counters, and both paid costs.
2. **The remaining cents parts:** theft, computed amounts, costs and an each-player selector. Most of these designs need another capability too, so apply the selection rule before choosing.
3. **Pile and slot variants**, starting with the shared "one on top, the rest on the bottom" operation of IV The Emperor, IX The Hermit and XVIII The Moon.
4. **Item recharge, temporary player stats, and the damage-to-controller condition.**
5. **Group damage selectors**, unblocked by the [group-damage migrations](IMPL_STATUS.md#r24-and-r173-group-damage-diagnosis).
6. **Counters, "if you do", cancelling everything unresolved, and item-to-soul.** These come before the characters, which depend on their starting items.
7. **Characters**, then **copies** last.

**Certification backlog.** Designs with public acceptance but no recorded certification include Stoney, I. The Magician, Decoy, Incubus, Chaos, Remote Detonator, Soul of Gluttony, Soul of Greed, Soul of Guppy, Wizoob, Holy Dinga, Yum Heart, and the ten [fixed-reward monsters](EFFECT_INVENTORY.md#r26-fixed-reward-monster-pack). Registered cards among the [46 designs without a destination](EFFECT_INVENTORY.md#base-game-v2-delivery-routing), such as Cursed Gaper and We Need to Go Deeper!, also need a decision.

### R20, R21, R22 and R25 — Residual card families

Continuous lane, in parallel with the numbered tasks. Finish the remaining cases without reopening the delivered providers. Each family is L and follows the R26 selection rule and fields above, plus the requirements below. Some cases need a capability from the [R26 order](#r26--next-base-game-v2-increments), which builds it once for every user:

- the damage-to-controller condition, for Guppy's Hairball and Swallowed Penny
- cancelling everything unresolved, for Broken Ankh, and item-to-soul, for Lost Soul

Curse of the Blind waits for the curse aura listed under R25. The other cases do not wait for each other.

| Family | Remaining work | Acceptance specific to the family |
|---|---|---|
| R20 Trinkets | **Broken Ankh:** a player would-die event, rolled prevention, and cancelling everything unresolved. **Counterfeit Penny:** the triggering player on `CoinsWouldBeGained`. **Guppy's Hairball:** damage-to-controller condition and a rolled partial prevention of 1, plus the untested Guppy tag on Trinkets. **Lost Soul:** turning an item into a soul, with a soul destination for a loot-origin card. **Swallowed Penny:** only the damage-to-controller condition, now that `gain_cents` exists. | Private look and public reveal stay distinct. Buried cards have no active subscriptions. A destroyed Trinket goes to loot discard. Lost Soul becomes exactly one soul. |
| R21 Interaction | Card-specific transfers, votes and payments still routed to R21 or R26. | Exchange is atomic and keeps counters. A stacked ability keeps its original controller. A tied vote destroys nothing. A failed cost changes nothing. Test an opponent's hand with different cards. |
| R22 Curses and souls | **Curse of the Blind:** a continuous aura whose source is a curse. Certification of the three bonus souls. | A curse fires for its new owner after a transfer. A bonus soul is claimed and retired once. |
| R25 Continuous effects | Add source kinds only for a real card, such as a curse aura or a monster static that depends on its own HP (Gemini, Larry Jr., Mask of Infamy). | The aura ends when its source leaves. Repeated queries never accumulate. |

R16 cards still waiting for effects: Battery Bum and The Bone, with their [requirements](EFFECT_INVENTORY.md#r1637-content-decisions). Uniform test hands and boards can hide a leak or a wrong target, so use distinct cards.

## LATER

Each item has an entry condition. Before starting one, expand it to the same fields as a NEXT milestone.

### R26 — Base Game V2 closure

XL. **Enter when** the needed families, open rulings and profiles are done.

- **Deliver** an exact manifest, characters with their starting items, the Eden and Cain setup exceptions, and selection by player count and options.
- **Designs.** Each of the 287 has a matching edition-specific definition, normal setup or entry, every required ability and a repeatable normal-play test. R26 owns every residual case in the [370-row index](EFFECT_INVENTORY.md#audit-row-routing), even where an earlier feature shipped.
- **Entries.** Verify the 20 provisional IDs and reconcile the 53 extra copies to reach 340 physical entries before filters. Reject missing, duplicate and unknown IDs.
- **Matches.** Mixed V2 decks pass victory, cap, replay and conservation checks.
- **Accounting.** Report registered, demo-wired, partial, certified, physical entries and open rulings separately. These sets overlap. A primitive, a fixture or a documentation change adds no credit.
- **Scope.** Every blocking ruling is closed. A design needed only at three or more players, such as Monster Manual or Razor Blade, still counts. Leaving one out needs maintainer approval. Rooms have [their own lane](#r222-and-r225--room-deck-and-first-room-cards) and do not count towards the 287. Other expansion cards stay outside.

### R17.1 and R17.2 — All-human table options

L. **Enter when** the maintainer prioritizes them. Timing and replay are ready. The maintainer requested table talk and undo on 18 December 2026. These two apply only when **every seat is human**. Tables with a CPU or AI seat, diagnostics and simulations keep explicit passing, no undo and unchanged traces.

**Table-talk priority (R17.1).** After an action, the priority holder chooses one option:

- **Resolve** records `PassPriority` for each remaining seat in turn order until the top entry resolves. With an empty stack it reads **Close window / continue**.
- **Give priority to** takes every seat that asked aloud. Priority goes to the first in turn order, and the seats before it pass. The list always shows every other seat, so it reveals nothing about hidden hands.

Skipped seats get no handoff, so the mode relies on fair play. It is a presentation shortcut and submits only offered commands, so commands, events and replay match explicit passing. Stop at a pending decision, a new stack entry, game end, or wherever a pass is not offered. Keep it out of the engine rules and CPU policies.

*Test* two to four seats with a non-first active seat, an off-turn request, two simultaneous requests, nested responses, the empty-stack label, a pending decision, and one table with a CPU seat.

**Undo (R17.2).** **u undo** joins back, inspect and quit in the CLI. One undo takes back the last table action: the chosen command and every pass recorded after it, including table-talk and forced passes. Repeating it goes further back.

- Rebuild the game from its profile and seed by replaying the remaining commands, and check the rebuilt digest. Do not reverse state in place.
- Refuse to undo a command that rolled, drew, revealed or shuffled, because the same seed would repeat a known outcome.
- Undone commands leave the trace. Clear the private view and hand the terminal to the seat that was acting.

*Test* undo after an action, after a Resolve or Give priority batch, repeated undo, nothing to undo, refusal at a roll, draw, reveal and shuffle, equal digests, conservation, and the same outcome when the same command is chosen again.

**Optional passing (R17.1).** This one is not limited to all-human tables. Investigate opt-in, revocable response preferences. A preference submits only the offered `PassPriority` for its own seat, keeps the offered action set, is checked again at each window and stops for mandatory choices. Test opt-out, off-turn responses, changed stack or roll state, and exact replay. The existing sole-pass helper stays the baseline.

### R17 and R18.6 — Save and resume

M. **Enter when** profiles and versioned traces are delivered. Requested by the maintainer on 22 December 2026.

- **Deliver** a way to stop a game and continue it later, first in the CLI and then in the graphical client.
- Save the profile ID, seed, commands and policy state. Rebuild the game by replaying them, as undo does. Do not save state in place.
- Reject a file from another version or profile, or a damaged one, with a clear message and no partial game.
- The file contains hidden information. Say so when saving, and show each seat only its own view after loading.

*Test* saving during a pending decision and with a stack in progress, equal digests after loading, and the same ending as a game that was never interrupted.

### R27 — Tutorial

L. **Enter when** the graphical alpha is done. Requested by the maintainer on 22 December 2026.

- **Deliver** a guided first game for someone who does not know the rules: turn, loot, purchase, attack, priority and souls.
- Use a fixed profile and seed with the normal engine and offered commands. The tutorial adds no rules.
- Each step cites the rule it teaches. The player can skip or leave at any time.

*Test* the whole guided game from start to end, a wrong action at each step, and leaving in the middle.

### R17.3 and R27 — Languages

L. **Enter when** the graphical technology is chosen. New screens use text keys from the start. Requested by the maintainer on 22 December 2026.

- **Deliver** the interface in English, Italian and Spanish, for the CLI and the graphical client.
- Keep each language in its own file. Adding a language means adding one file, with no code change.
- A missing text falls back to English, and a check lists missing or unused keys.
- The language never reaches the engine: commands, events, traces and digests are identical in every language.
- Card names and card text stay in English until a translation source and its rights are approved.

*Test* complete files for the three languages, plurals and values inside sentences, long labels, and one seeded game with equal digests in each language.

### R18.4–5 and R19.4–5 — Performance and variants

M. **Enter when** correctness contracts are stable and there is a measurable question.

- Add a larger, versioned correctness panel beside the fixed 20 seeds and the [second panel](#engineering-quality--second-panel-with-the-scoring-bot). Choose seeds that exercise long games, other starting seats and policies, short piles, decisions and known failures. Publish the composition and cap rationale first. It adds to card acceptance and never replaces it.
- Million-game runs and multiprocessing belong here. The first comparison does not need them: at the [measured speed](IMPL_STATUS.md#r1813-and-r186-batch-runs), 500 games take about 16 minutes in one process with the combat bot and about 7 with the scoring bot, and shards can run side by side.
- Measure on controlled hardware, log settings and profiles. Adopt only measured gains with identical outcomes and digests.

### R19 — Expected card value in cents

XL, split into the three steps below. **Enter when** the [first controlled comparison](#r1913--r196--first-controlled-comparison) is published. Requested by the maintainer on 23 December 2026.

**Goal.** Give every card a value in one unit, where A Penny! (`b2-a_penny`) is worth 1¢. The idea comes from expected goals (xG) in football: estimate what a card should be worth in a situation, then compare it with what the card produced.

- **Working definition,** which the study must test: a card is worth the number of cents that would raise its owner's chance of winning by the same amount.
- **Record.** For each card, save the expected value, the value produced, the sample size and the uncertainty, split by situation, for example turn, cents and souls. Each value names its profile, bot and number of seats, because it can change with them. Build on the per-card record of the [exposure pilot](#r19--exposure-pilot), without widening the pilot.
- **Method.** Compare games with and without the card on paired seeds. A win rate among the games where the card appeared is not enough, because owning cards also follows from winning. A [paper on Magic drafts](https://arxiv.org/abs/2604.18314) explains why such win rates can be heavily biased, even though players find them useful. A ranking built from correlation alone stays [out of scope](#out-of-scope).
- **Bot prices are not evidence.** The [scoring bot](IMPL_STATUS.md#r19-scoring-policy) already uses prices in cents, such as 10 for a purchase. They are assumptions and never show what a card is worth.

The steps, in order:

1. **Loot and treasure items.**
2. **Monsters and events,** after [deciding](#decisions) whose value is measured and how to count rewards, souls and the risk of death.
3. **Rooms,** after [R22.5](#r222-and-r225--room-deck-and-first-room-cards). A room affects the whole table for a variable time, so "no single number is meaningful" is a valid result.

*Test* that A Penny! gives 1¢ and 2 Cents! gives 2¢ within the stated uncertainty, or explain the gap, for example by the loot play they use. A second run reproduces the values. Recording changes no command, event or digest.

### R19 — Learned and language-model bots

XL, split by bot. **Enter when** the [first controlled comparison](#r1913--r196--first-controlled-comparison) is published. Requested by the maintainer on 23 December 2026.

**Goal.** Stronger bots, as separate deliveries in this order: a learned evaluation bot, then one driven by a language model (LLM). The Monte Carlo bot is [R28.4](#r284--longer-look-ahead). Both bots here read only their seat's `Observation` and choose only among the offered commands.

- **Learned evaluation.** A simple statistical model, such as a regression, estimates the chance of winning from what the seat can see. The bot picks the command that raises it most. Train the model on recorded batch games and test it on games it has not seen. Save its version and a reference to its training data. The same seed and model give the same game.
- **Limit of the learned model.** It may support the [card values](#r19--expected-card-value-in-cents), but its estimates come from correlation, so on their own they are not evidence of a card's value.
- **LLM.** Its answers are not reproducible, so save the model version, the prompt and every choice, and replay from the saved commands without calling the model. An invalid answer falls back to the scoring bot and is counted. This bot is optional and stays out of CI and the panels. It has a cost limit per game, and API keys never enter the repository or the traces.
- **Options, only if a measured need appears.** Tune the scoring bot's prices by playing variants against each other, as a cheap baseline. Calculate dice outcomes exactly for short decisions such as attacks, as a component of another bot. Tuned prices are not evidence of a card's value either.
- **Reinforcement learning** stays [out of scope](#out-of-scope). The learned bot trains on recorded games of existing bots, not by playing against itself.

**Exit.** Compare each bot with the scoring bot on paired seeds with reversed seats. Publish the result and the cost per decision, even if the bot is weaker. Then repeat the card values with the strongest reproducible bot, to see which ones depend on the bot.

### R28.4 — Longer look-ahead

XL. This is the Monte Carlo bot. Split it before it starts. **Enter when** [R28.3](#r283--look-ahead-on-imagined-games) is merged and a measured case shows that the end of the turn is too early to stop. Approved by the maintainer with R28 on 23 December 2026.

- Try answers while something is on the stack. The imagined game must then rebuild the stack and its pending choices.
- Look through the turn of a rival. A prototype with 4 games for each offer won 42% ± 15 of 52 games against `scoring`, so it needs more games or a better value at the end.
- Reuse the imagined games of R28.3, without a second simulator. Hidden cards still come from what the seat can know, never from a copy of the real game. The policy keeps its own seeded RNG and a budget counted in simulations, not in time, so the same seed gives the same game.
- Measure the cost first. One full game takes [about a second](IMPL_STATUS.md#r19-scoring-policy) today with the scoring bot, so consider short simulations that end with the estimate of the [learned model](#r19--learned-and-language-model-bots), if it exists by then.

**Exit.** Compare it with `scoring` and `lookahead` on paired seeds with reversed seats. Publish the result and the cost per decision, even if the bot is weaker.

### R27.1–5 — Graphical alpha

L. **Enter when** R17 views and a stable profile exist and the human value is confirmed. It needs no full catalog. Licence checks may start earlier. So may the [interaction prototype](#r271--graphical-interaction-prototype), which is in NEXT and sets the layout for this slice. Full task wording is in the [previous roadmap][prev-r27].

| Task | Must deliver |
|---|---|
| R27.1 Foundation | The technology chosen from the prototype, which compares PySide6, pygame-ce and a local web page. Optional GUI dependencies. No rules, hidden state, RNG or mutable `Game` in the client. |
| R27.2 Artwork | Edition-correct fronts and backs, matched by printed ID such as `b2-jawbone`, with a local cache, enlarged preview and safe fallback. Check permissions before bundling, and keep a user-supplied path. Never render a hidden face from privileged state. |
| R27.3 Board | All public zones and own hand in the prototype's layout, driven by offered engine actions, with stable identity and stale-selection handling. Basic keys, and the available, unavailable, charged and exhausted states with an icon or text as well as colour. |
| R27.4 Human against AI | One human against one AI, then more AI seats, from setup to victory without the CLI. Both use the same viewer. AI pacing changes neither RNG nor priority. |
| R27.5 Stack and decisions | An always visible stack with one readable sentence per entry, its targets, dice and windows, and a short history of what resolved. Active player, priority holder and decision owner stay distinct. |

**Exit.** The same commands as the CLI, no private leak, and startup still works without the GUI. Without artwork rights, distribute no artwork.

### R27.6–10 — Graphical beta and release

XL. **Enter when** the alpha is done and effect feedback, accessibility and configuration are ready. Difficulty labels also need R19 results. The release also needs R18.6 replay, the certified R26 profile and tested packaging. Full task wording is in the [previous roadmap][prev-r27].

| Task | Must deliver |
|---|---|
| R27.6 Card states | Beyond the basic states of R27.3: selected, targeted and affected states with icons or text as well as colour. Eternal state, counters, modifiers and their durations. No hidden effect sources. |
| R27.7 Usability | Inspection, tooltips, target links, animations, full history, complete keyboard use, reduced motion and colour-independent cues. Skipping animation changes no outcome. |
| R27.8 Match setup | Profile, seed, seats, policies and pacing. Label incomplete profiles. Difficulty labels need measured behaviour (R19). Only the highest level may know the deck lists ([R28.3](#r283--look-ahead-on-imagined-games)). |
| R27.9 Replay tools | Step through R18.6 traces, find a divergence and export a bug report. Privileged views stay separate, and the AI is not run again. |
| R27.10 Release | Certified Base V2 profile, packaging and licences checked, platform instructions, automated and manual UI acceptance. |

**Exit.** A person completes local games against AI without the CLI. Cover purchase, attack, off-turn response, pending die, cancellation, invalid target, recharge, delegated choice and modifier expiry. Traces and digests are identical with animations on, off and headless. Headless installs contain no GUI dependency. A failing engine rule returns to its original owner. A client workaround never counts as certification.

### CI 6b — `src/` layout

L. **Enter when** 6a and 1c are done **and** a documented benefit justifies the move. One atomic PR moves `foursouls` and `agents` and aligns setuptools, package data, Pyright, tests, scripts, helpers and the quality runner. Editable install and wheel pass, thresholds stay equivalent, fingerprints change only by path, and the panel matches for every seed.

### Four Souls Rebalanced — Feasibility study

XL. **Enter when** the [R27.10 release](#r27610--graphical-beta-and-release) is done and [card values](#r19--expected-card-value-in-cents) exist with at least two different bots. Requested by the maintainer on 23 December 2026. It has no milestone ID, like the Engineering quality tasks.

**Goal.** At the very end of the project, use the collected statistics to decide whether a rebalanced version of Four Souls is worth making.

- **Deliver first** a report for the maintainer's decision: which cards or rules are out of line, by how much and with what uncertainty. "Change nothing" is a valid outcome.
- **If the maintainer approves,** propose small changes to the text or numbers of single cards, or to single gameplay rules. Each has its evidence and expected effect, and is tested alone before being combined.
- **Official cards and rules stay unchanged.** Variants use the existing loaders and rulesets, with their own IDs and profile. They never count towards the 287 designs and are never presented as official.
- **Publishing** it outside the repository needs a rights check and a separate decision.

*Test* each change on new seeds, not those that revealed the problem, and check its effect on other cards. Add games between people, because statistics do not measure fun.

## OUT OF SCOPE

These create no work until a concrete case and maintainer approval exist:

- Expansion cards other than [rooms](#r222-and-r225--room-deck-and-first-room-cards), online multiplayer and reinforcement learning.
- An engine rewrite, a new rules framework, a second CI system and unmeasured optimization.
- Publishing artwork or packages without rights or a separate decision.
- A causal card ranking built from correlation alone.
- Reserved optional slots: R14.5, R15.6–7, R16.5–6, R17.4–5, R20.4–5 and R21.4–5. R18.4–5 and R19.4–5 follow their LATER entry condition.

## Dependency map and critical path

```mermaid
flowchart LR
  SP[Second panel] --> PU[Purchase declaration]
  PU --> E[R19: exposure pilot]
  E --> CP[R19: comparison profile]
  CP --> C[R19: 500-game comparison]
  FI[R18: failure injection] --> C
  RF[Rules corrections] --> C
  AU[Rulebook coverage check] --> C

  E -.cards never used.-> KR[R28.2: card reader]
  PU --> V1[R28.1: table facts in the view]
  V1 --> KR
  KR --> CP
  KR --> LA[R28.3: look-ahead]
  LA -.second policy.-> C
  LA --> LL[R28.4: longer look-ahead]

  I[R26: increments] --> F[R20-R22, R25: residual families]
  I --> Z[R26: Base V2 closure]
  G[R26: group-damage designs] --> Z
  F --> Z

  A6[CI 6a: wheel] --> C6[CI 6c: artifact]
  A6 -.if justified.-> B6[CI 6b: src layout]

  RD[R22.2: room deck] --> RC[R22.5: room cards]

  VP[R17.3: targets and prompts] --> X[R27.1: interaction prototype]
  X --> GA[R27.1-5: alpha]
  GA --> GB[R27.6-8: beta]
  GA --> TU[R27: tutorial]
  X --> LG[R17.3 + R27: languages]
  GB --> GR[R27.9-10: release]
  C -.difficulty labels.-> GB
  LA -.highest difficulty level.-> GB
  Z --> GR
  C6 --> GR

  C --> CV[R19: card values]
  C --> SB[R19: stronger bots]
  RC -.rooms step.-> CV
  CV --> RB[Rebalanced: feasibility study]
  SB --> RB
  GR --> RB
```

| Goal | Critical path | Free to run in parallel |
|---|---|---|
| First comparison | Second panel → purchase declaration → exposure pilot → R28.1 → R28.2 → comparison profile → comparison. The comparison also needs failure injection, the rules corrections and the coverage check | R28.3, the rules corrections, the coverage check, and the list and certifications of the comparison profile. No GUI or full catalog is needed. |
| Base V2 release | Identity per design → missing contracts → entry and public proof → certification → full reconciliation and profile matches | Copy mapping, rulings and group-damage cards |
| Rooms | Room deck → room cards | Choosing the first pack |
| Package | 6a → 6c. Separately, 6a + 1c → 6b if justified | 2b, 5c and mutation targets |
| Client | R17.3 targets and prompts → interaction prototype → alpha, which also needs a profile → beta → release with R18.6, R26 and packaging | Targets and prompts, the prototype and licence checks |
| Card values and rebalancing | Comparison → card values and stronger bots → feasibility study, which also needs the R27 release. The rooms step of the card values needs the room cards | Card values and stronger bots, once the comparison is published |

This is an order of dependencies, not a time estimate. Delivered foundations (the replay baseline, the game profiles, the batch runs, the scoring policy, Chest identity, the group-damage migrations, R15, R16, R17.6, R20.1, R21.1–3, R22.1, R23.1–3, R24, R25) are left out of the graph.

## Engineering quality and CI/CD

Python 3.12 is the only supported and tested interpreter since [PR #84](https://github.com/alepiaz/FourSouls/pull/84). Older 3.11 and 3.12 comparisons are historical. The [technical reference](docs/PYTEST_CICD_ROADMAP.md) keeps procedures and measurements. The step names below are local to that plan and are not milestone IDs.

| Step | Status | Result, or exit still owed |
|---|---|---|
| 1a Strict configuration | Done, [#66](https://github.com/alepiaz/FourSouls/pull/66) | Unknown markers and bad keys fail. |
| 1b Empty parameters | Done, [#67](https://github.com/alepiaz/FourSouls/pull/67) | An empty parameter set fails at collection. |
| 1c `importlib` mode | Done, [#68](https://github.com/alepiaz/FourSouls/pull/68) | Test helpers resolve locally and in CI. |
| 2a Shared setup fixture | Done, [#69](https://github.com/alepiaz/FourSouls/pull/69) | Each test builds its own state. |
| 2b Scope and teardown | **Open**, [NEXT](#ci-2b-and-5c--fixture-scope-and-suite-timing) | Close without a diff if the evidence is sufficient. |
| 3a Case names | Done, [#70](https://github.com/alepiaz/FourSouls/pull/70) | One readable ID per case for the chosen group. |
| 3b Verified duplication | Done, [#71](https://github.com/alepiaz/FourSouls/pull/71) | Merge cases only when setup, action and assertions match. |
| 4a Local smoke | Done, [#72](https://github.com/alepiaz/FourSouls/pull/72) | `python -m pytest -m smoke` selects 3 tests. |
| 4b Smoke in CI | Decided, [#73](https://github.com/alepiaz/FourSouls/pull/73) | Smoke stays local. No dedicated CI step. |
| 5a Random order | Done as a manual experiment, [#74](https://github.com/alepiaz/FourSouls/pull/74) | Pytest seeds 104729 and 130363 passed. They are not game seeds. |
| 5b Parallel run | Done as a manual experiment, [#75](https://github.com/alepiaz/FourSouls/pull/75) | On 3.12: 3.65 s serial against 3.13 s with two workers plus 0.63 s to install. |
| 5c Decision | Decided, [#76](https://github.com/alepiaz/FourSouls/pull/76) | Serial stays the reference. Both experiments start by hand. |
| 6a Wheel test | **Open**, [NEXT](#ci-6a-and-ci-6c--verified-package-artifact) | No wheel job exists. |
| 6b `src/` layout | **Deferred**, [LATER](#ci-6b--src-layout) | Needs 6a, 1c and a documented benefit. |
| 6c Verified artifact | **Open**, [NEXT](#ci-6a-and-ci-6c--verified-package-artifact) | Follows 6a directly. It no longer waits for 6b. |

**Re-measurement is due.** The suite has grown since decisions 4b and 5c, and the plan says to measure again when its size changes. See [the task in NEXT](#ci-2b-and-5c--fixture-scope-and-suite-timing).

**Controls to keep.** Changing any of these needs a stated reason in the PR and maintainer approval:

- The full serial suite and the fixed panel on every PR to `main`.
- The engineering quality ratchet, with coverage floors, complexity limits and fingerprints.
- The dependency audit and the Git history secret scan.
- Smoke as a local shortcut only. It never replaces the suite.
- Random order and xdist as manual experiments.
- Mutation review as a separate check, [currently broken](#engineering-quality--mutation-targets).

## Open decisions and risks

### Decisions

| Question | Owner and gate |
|---|---|
| Which obligation is consumed when several restricted and unrestricted attack grants fit one declaration, and what if none is legal? | R23.4, before Portal, Conquest, Envy or Ambush!. Test several grants, optionality, cancellation and a forced end. |
| Does Ambush! grant two more deck attacks, or two in total? | R23.4 ruling, before the card. |
| At what stage and amount do Dople, Evil Twin and Rage Creep duplicate damage, and how are linked instances prevented? | R24, before these cards. Test two seats, both neighbours and shields, with no recursive copy. |
| Does looking at an empty deck recycle its discard? | R20. State the interpretation in [pile_operations.py](foursouls/engine/pile_operations.py) and test it. |
| What happens when a deck and its discard cannot supply a full draw and the card does not say? | R20, before the first card that needs it. |
| Who claims a bonus soul when two players qualify at the same time? | R22, before bonus-soul certification. |
| Does an "enters play" ability of the starting room trigger during setup, and does it resolve before the first turn? | R22.2, before a room such as Dice Room 1. The rulebook does not say. |
| Who are the attacker and defender in Satan!'s text? | R26, before the card. |
| Is Conjoined Fatty a Base Game V2 design? | R26, before certification. The official entry found was Summer of Isaac. |
| Whose value is measured for a monster, an event or a room? | R19, before step 2 of the [card values](#r19--expected-card-value-in-cents). Decide also how to count rewards, souls and the risk of death. |

For other per-card ambiguities the audit row records the dispute. Add the official citation and a test that tells the readings apart. Unresolved designs stay out of certified totals.

**Settled ruling (R24, 22 December 2026).** When one ability damages each monster and each player, as Mama Mega does, the monsters take their damage before the players. The rulebook settles the order inside each half but not between them. The maintainer followed its rule for "each player and each monster dies", which puts monsters first.

**Settled ruling (R25.4).** A cancelled attack roll does not use up "first attack roll". Count finalized attack rolls per roller each turn, including misses. A reroll keeps the original roll's identity.

**Settled decision (R28, 23 December 2026).** The [rulebook](https://foursouls.com/rules/extended-rulebook/) does not say whether players may know which cards the decks contain. A bot imagines hidden cards from those it has seen. Only the highest difficulty level may know the deck lists, and never their order or a rival's hand.

### Risks

| Risk | Signal | Response |
|---|---|---|
| Incompatible replay | Divergence at setup or at a command | R18 blocks the change that caused it, keeps the first difference and compares state, events, legal actions and configuration. Never recompute the expected value. |
| Hidden information leak | A private source enters `DamageOutcome.used`, or an unauthorized seat can tell two secret states apart | R17 checks serialization, logs and legal actions before that source is enabled. |
| Wrong denominator | One name with several keys, or a 3+ card counted as missing at two seats | R26 separates design status from profile inclusion. |
| Biased inference | No use of the card, a large seat gap or many caps. The combat bot reaches the cap in [15 games of 100](IMPL_STATUS.md#r1813-and-r186-batch-runs) | R19 publishes exposure and denominators, and fixes unit, precision and censoring rules in advance. |
| Growing debt | More complexity in `run_seed`, or new imports from the CLI | R18 checks the [baseline](CODE_QUALITY.md) and extracts only the changed path. |
| Conflicting work | `main`, an open PR or a delivery checkpoint disagree | Stop before writing and reconcile. |

A conservation or privacy defect stops the affected path until it is fixed.

### Open follow-ups

Items kept from earlier reviews. None blocks NOW. Display and test items can join a PR that already opens the same file. **Rules changes**, marked below, need their own candidate and a panel comparison, because they can change seeded traces.

| Owner | Item |
|---|---|
| R17.3 | `DamageOutcome.used` is not filtered to public sources. All current sources are public. |
| R17.3 | Hand-card and soul target labels carry no copy number, so equal copies give duplicate menu entries ([actions.py](foursouls/engine/actions.py)). |
| R17.3 | The label scan matches only `(slot N`, `[slot N`, `slot 0` and `#N`. Extend it or narrow the claim. Its sample also predates the "added" damage wording ([test](tests/acceptance/test_viewer_cli.py)). |
| R17.3 | Debug shows no physical copy ID for a source that has left the board ([render.py](foursouls/cli/render.py)). |
| R17.3 | The combat preview does not show when a shield expires. |
| R17.3 | The stack panel does not show who an ability damage entry will hit, so the entries of one Blank Rune look alike. [Its own task](#r173--damage-targets-and-decision-prompts) is in NEXT. |
| R17.3 | The stack panel does not show which deck Sack Head chose, or which mode Incubus chose. |
| R17.3 | The hand discard in printed sequences records display names in its event payload. No production card uses it yet. |
| R20 | The rejection snapshot in the [Trinket tests](tests/acceptance/test_r20_trinket_pack.py) omits shop and monster slots. |
| R20 | Looking at an empty deck with a non-empty discard is untested. A look never recycles, so after both piles were empty, later discards stay unseen until the next draw. |
| R20 | Moving a card to the bottom with Cain's Eye emits no public event. |
| R22 | Tests do not show a transferred curse firing on its new owner's turn, or an opponent's view of a mixed hand during Curse of Amnesia. |
| R22 | Not reachable through public commands yet: Curse of Pain's source leaving while its trigger waits, two copies of one curse, and a control change between trigger and resolution. |
| R23.4 | **Rules change.** `BuyShop` chooses and pays in one command, with no declaration window. Buying the top treasure card is not offered, so Steamy Sale!'s shop-only discount is untested against it. |
| R23.4 | **Rules change.** The mandatory unrestricted extra attack is not implemented. Test Portal against Monster Manual, an impossible forced grant with forced end of turn, and several grants at once. |
| R23.4 | **Rules change.** The first seat always starts. The rulebook gives the first turn to the saddest player, or to a random one. Choose fairly in new CLI games. The fixed panel and `mixed-edition-demo` keep their first seat and RNG order. |
| R23.4 | **Rules change.** At end of turn the engine discards the excess hand by position. The player does not choose. |
| R24 | **Rules change.** The rulebook makes the game the source of "take damage". Several events and monsters record the card instead. Add a game-sourced primitive before a card reads that source. |
| R24 | A player at 0 HP still takes damage, but none is marked (rulebook, Damage). `DamageOutcome.committed` reports the full amount instead of zero. Keep `DamageDealt`, because the player did take damage. |
| R24 | **Rules change.** No player can act between a death trigger resolving and the rewards. An added slot left empty by an empty supply is not refilled later. |
| R24 and R26 | Wizoob lacks a test for a changed soul area and for a cancelled trigger. Holy Dinga lacks healing tests during pending, prevented and committed death. |
| R26 | **Rules change.** Bony (Four Souls+ V2) triggers on attacks against any monster. By the same rule it should react only to attacks against itself. |
| R26 | **Rules change.** Setup has no player-count filter, so a two-player layout keeps 3+ cards such as Razor Blade. |
| R26 | Title audit for all implemented cards, including "Swarm Of Flies", "Xl Floor!" and the mixed-demo printings. |
| R26 | Covering a roll-trigger pack monster is tested at unit level only. No registered card grants an extra turn, so Famine's interaction uses a queued one. |

## Definition of Done

A candidate is done when every applicable line has evidence on its exact SHA.

**Behaviour**

- [ ] Real YAML where practical, through `setup_game()`, `Game.get_legal_actions()` and actor-bound `Game.step()`.
- [ ] Valid command, wrong actor, invalid or stale choice, and cancellation where legal. A rejected command leaves state, passes and RNG unchanged.
- [ ] Event order, costs, prevention and once-only outcomes match the official text. Deviations are declared with a citation.
- [ ] Every physical card is in one place, and listeners register and retire once.
- [ ] Other seats learn nothing new. States that differ only in secrets look the same to them.
- [ ] Replay reproduces commands, events and final state.

**Checks** (Python 3.12 with the `dev` and `quality` extras)

```bash
python scripts/quality.py
python -m foursouls.diagnostics --output diagnostic-report
git diff --check
```

- [ ] The quality runner passes. Its coverage pass counts as the full suite.
- [ ] For gameplay or simulation, the fixed panel is compared with its parent for every seed. Explain each intended change, update the [expected values](IMPL_STATUS.md#expected-values-of-the-fixed-panel) in the same PR, and investigate any error, cap or divergence.
- [ ] The CLI is exercised when interaction changes.
- [ ] The full diff is reviewed with [CODE_REVIEW.md](CODE_REVIEW.md), with a disposition for each critical finding.
- [ ] CI passes on the PR head. Local and CI results are reported separately.

**Card certification.** All rows of the design are covered: every mode, target and shared interaction. The maintainer decides explicitly. Ask before freezing the candidate, and record the mark and what it does not cover in the same PR as the card. No test layer replaces another: unit, integration, printed-card acceptance, invariants, fixed seeds and research each prove a different thing.

**Documentation-only PRs** need `git diff --check`, working links and anchors, no non-documentation change, and CI.

## Roadmap maintenance and agent handoff

**Before starting**

1. Read [AGENTS.md](AGENTS.md). Check `main` and open PRs. The `delivery-state` branch on `origin` holds the coordination journal and shows whether another session owns a delivery. If you use the delivery plugin, also read its private checkpoint.
2. Take the first open NOW task whose prerequisites pass. If none is available, take the highest NEXT task that does not cross a dependency. The continuous lanes at the end of NEXT run in parallel and are not in that order.
3. Look for its exit evidence in code and tests. **If it is already met, update the documents instead of building it again.**
4. If a prerequisite fails, record the first failing case and suspend only what depends on it.
5. Work on a dedicated branch. Never push to `main` or merge without authorization.

**Ask the maintainer when**

- a new ID, a different order, a wider scope or a changed quality threshold is needed
- the rulebook and the printed card leave a ruling open
- a certification, a card selection or a default-demo change is due
- publishing outside the repository, or committing generated evidence, is proposed

**Record for each delivery, in the PR description:** task ID, source, base and head SHA, commands with results, local and CI status, deviations and the next blocker.

**After each PR**

- Update only the documents that own the changed facts, in the same PR.
- Move a task only when all its exit criteria have evidence, and keep one line with the PR in the traceability table. Remove finished detail from the queue. Git keeps it.
- **Never leave NOW without an open task.** When a PR closes the last one, first review the whole roadmap for tasks to split, changes of direction, big gaps and priority. Then discuss the findings with the maintainer: which wanted tasks or milestones are missing, and what to remove or reorder. Then the same PR adds what was approved and moves the first NEXT item whose prerequisites pass into NOW, with `**Status:** ready`. This follows the existing order, so it needs no separate approval (maintainer directive, 22 December 2026).
- If a test contradicts a closed item, reopen the smallest failing case.
- Refresh the baseline table when its values change.
- Do not start a second queue in another document. The [Four Online Souls study](docs/research/four-online-souls/README.md) stays historical research. What the client takes from it is decided in [R27.1](#r271--graphical-interaction-prototype).

## Historical milestone traceability

Dispositions: **Completed**, **Retained**, **Modified**, **Split**, **Consolidated**, **Deferred**, **Removed**, **Superseded**. Completed work keeps its regression tests. Older detail is in the [previous roadmap][prev] and in Git.

| Original initiative | Disposition | Where it is now |
|---|---|---|
| Sprints 0–11 | Completed | [Status table][prev-status] and [sprint records](changelogs/) |
| Sprint 12, characters and ability window | Completed | [Previous section][prev-s12] |
| Sprint 13, monster abilities. Its release R13.5 is Headless Horseman | Completed, [#4](https://github.com/alepiaz/FourSouls/pull/4) | [Previous section][prev-s13] |
| Sprint 13.5, ability architecture | Completed, [#5](https://github.com/alepiaz/FourSouls/pull/5) | [Previous section][prev-s135] |
| Sprint 14, cancellation | Completed, [#6](https://github.com/alepiaz/FourSouls/pull/6). R14.5 stays reserved | [Previous section][prev-s14] |
| Sprint 14.5, stabilization | Completed, [#3](https://github.com/alepiaz/FourSouls/pull/3) | [Previous section][prev-s145] |
| V2 Demo Pack | Completed, [#9](https://github.com/alepiaz/FourSouls/pull/9) | [Evidence](IMPL_STATUS.md#demo-pack-diagnostic-results) |
| R15 dice | Completed, [#17](https://github.com/alepiaz/FourSouls/pull/17). R15.6–7 reserved | [Evidence](IMPL_STATUS.md#r15-dice-on-stack-and-roll-control) |
| Engineering quality checkpoint | Completed, [#18](https://github.com/alepiaz/FourSouls/pull/18). Mutation repair split out | [Quality section](#engineering-quality-and-cicd) |
| Engineering quality, expected panel digest | Completed, [#113](https://github.com/alepiaz/FourSouls/pull/113) | [Baseline](#current-verified-baseline), [evidence](IMPL_STATUS.md#expected-values-of-the-fixed-panel) |
| R16 metadata, sequences and cancellation | Completed, [#11](https://github.com/alepiaz/FourSouls/pull/11), [#15](https://github.com/alepiaz/FourSouls/pull/15), [#19](https://github.com/alepiaz/FourSouls/pull/19). R16.5–6 reserved | [Evidence](IMPL_STATUS.md#r1637-cancellation-and-item-activation), Battery Bum and The Bone in NEXT |
| R17.1–3 viewer, menus and passing | Completed, [#23](https://github.com/alepiaz/FourSouls/pull/23), [#30](https://github.com/alepiaz/FourSouls/pull/30), [#42](https://github.com/alepiaz/FourSouls/pull/42) | [Evidence](IMPL_STATUS.md#r17-early-viewer-and-cli-slice) |
| R17.3 names, labels, preview and damage outcome | Completed, [#78](https://github.com/alepiaz/FourSouls/pull/78)–[#81](https://github.com/alepiaz/FourSouls/pull/81). Review items split out | [Open follow-ups](#open-follow-ups) |
| R17.3 note on area damage | Modified: from a display note to a rules investigation. Completed: diagnosis [#104](https://github.com/alepiaz/FourSouls/pull/104), Blank Rune [#105](https://github.com/alepiaz/FourSouls/pull/105), Mama Mega [#106](https://github.com/alepiaz/FourSouls/pull/106) | [Evidence](IMPL_STATUS.md#r24-and-r173-group-damage-diagnosis) |
| R17.6 integrated CLI exit | Completed, [#47](https://github.com/alepiaz/FourSouls/pull/47) | [Evidence](IMPL_STATUS.md#r176-integrated-cli-exit) |
| R17.1 table talk, R17.2 undo and optional passing | Deferred | [LATER](#r171-and-r172--all-human-table-options) |
| Human-playability integration and manual CLI follow-up | P0 and P1 completed through #30, #33–#42 and #78–#81. P2 deferred | [Original criteria][prev-cli], LATER |
| R18 statistics pipeline | Split into baseline, profiles, batch, failure injection and performance. The first three are completed | [NEXT](#r1813--r186--failure-injection-and-generated-sequences), [LATER](#r1845-and-r1945--performance-and-variants) |
| R18.1–3 and R18.6 batch runs | Completed: runner, seeds, totals and merge [#111](https://github.com/alepiaz/FourSouls/pull/111), then the summary mode with its measurements [#112](https://github.com/alepiaz/FourSouls/pull/112) | [Evidence](IMPL_STATUS.md#r1813-and-r186-batch-runs) |
| R23.4 starting coins and profile, with R18.1–3 and R18.6 | Completed: baseline [#102](https://github.com/alepiaz/FourSouls/pull/102), extraction [#109](https://github.com/alepiaz/FourSouls/pull/109), then the 3¢ profile and CLI default [#110](https://github.com/alepiaz/FourSouls/pull/110) | [Evidence](IMPL_STATUS.md#r234-and-r18-game-profiles) |
| R18.6 and R23.4 replay compatibility baseline | Completed, [#102](https://github.com/alepiaz/FourSouls/pull/102) | [Baseline](#current-verified-baseline), [replay test](tests/unit/test_scenario.py) |
| R19 heuristic bot and comparison | Modified: scoring policy, exposure pilot, comparison profile, then the comparison. The first is completed. Card reading moved to R28 | [NEXT](#r19--exposure-pilot) |
| R19 scoring policy | Completed (R19-scoring-policy) | [Evidence](IMPL_STATUS.md#r19-scoring-policy) |
| R20.1, R20.2, R20.3 and R20.6 | Completed, [#12](https://github.com/alepiaz/FourSouls/pull/12), [#24](https://github.com/alepiaz/FourSouls/pull/24), [#48](https://github.com/alepiaz/FourSouls/pull/48)–[#50](https://github.com/alepiaz/FourSouls/pull/50) | [Evidence](IMPL_STATUS.md#r201-movement-and-pile-operations) |
| R20 Trinkets | Five certified on [#82](https://github.com/alepiaz/FourSouls/pull/82). Five retained | [NEXT](#r20-r21-r22-and-r25--residual-card-families) |
| R21.1–3 and R21.6 | Completed, [#51](https://github.com/alepiaz/FourSouls/pull/51)–[#54](https://github.com/alepiaz/FourSouls/pull/54) | [Evidence](IMPL_STATUS.md#r213-base-game-v2-interaction-pack) |
| R22.1, R22.3, R22.4 and R22.6 | Completed, [#55](https://github.com/alepiaz/FourSouls/pull/55)–[#58](https://github.com/alepiaz/FourSouls/pull/58) | [Lifecycle tests](tests/acceptance/test_curse_lifecycle.py), [bonus soul tests](tests/acceptance/test_bonus_soul_claims.py) |
| R22 curses | Amnesia, Pain and Loss certified on [#85](https://github.com/alepiaz/FourSouls/pull/85), Greed on [#100](https://github.com/alepiaz/FourSouls/pull/100). The Blind retained | NEXT |
| R22.2 and R22.5 rooms | Modified: back in scope by maintainer decision on 22 December 2026, as an optional deck outside Base V2 | [NEXT](#r222-and-r225--room-deck-and-first-room-cards) |
| R23.1–3, R23.5 and R23.6 | Completed, [#13](https://github.com/alepiaz/FourSouls/pull/13), [#14](https://github.com/alepiaz/FourSouls/pull/14), [#16](https://github.com/alepiaz/FourSouls/pull/16), [#21](https://github.com/alepiaz/FourSouls/pull/21), [#25](https://github.com/alepiaz/FourSouls/pull/25), [#41](https://github.com/alepiaz/FourSouls/pull/41) | [Timing](IMPL_STATUS.md#r236-cross-window-timing) |
| R23.4 timing | Completed for scheduling, setup and combat, [#26](https://github.com/alepiaz/FourSouls/pull/26) and [#30](https://github.com/alepiaz/FourSouls/pull/30). Purchase declaration, hand-limit choice, the mandatory extra attack and the obligation ruling retained | [Follow-ups](#open-follow-ups), [decisions](#decisions) |
| R24.1–5 and Tasks groups 1–3 | Completed, [#27](https://github.com/alepiaz/FourSouls/pull/27), [#28](https://github.com/alepiaz/FourSouls/pull/28), [#33](https://github.com/alepiaz/FourSouls/pull/33)–[#36](https://github.com/alepiaz/FourSouls/pull/36), [#39](https://github.com/alepiaz/FourSouls/pull/39), [#40](https://github.com/alepiaz/FourSouls/pull/40) | [Evidence](IMPL_STATUS.md#r245-integrated-combat-and-death-scenarios) |
| R25.1–5 and Stoney | Completed, [#45](https://github.com/alepiaz/FourSouls/pull/45), [#59](https://github.com/alepiaz/FourSouls/pull/59)–[#63](https://github.com/alepiaz/FourSouls/pull/63). Stoney certification retained | [Previous section][prev-r25], NEXT backlog |
| R26 fixed-reward pack and I. The Magician | Completed, [#43](https://github.com/alepiaz/FourSouls/pull/43), [#44](https://github.com/alepiaz/FourSouls/pull/44). Certification retained | NEXT backlog |
| R26 packs A, B and C | Completed and certified, [#86](https://github.com/alepiaz/FourSouls/pull/86), [#90](https://github.com/alepiaz/FourSouls/pull/90), [#92](https://github.com/alepiaz/FourSouls/pull/92) | [Inventory](EFFECT_INVENTORY.md#r26-roll-trigger-monster-pack) |
| R26 ready designs A, B and C | Completed and certified, [#94](https://github.com/alepiaz/FourSouls/pull/94), [#96](https://github.com/alepiaz/FourSouls/pull/96), [#98](https://github.com/alepiaz/FourSouls/pull/98). All 20 eligible designs used | [Inventory](EFFECT_INVENTORY.md#r26-ready-designs-pack-a) |
| R26 cents pack | Completed and certified, [#100](https://github.com/alepiaz/FourSouls/pull/100) | [Inventory](EFFECT_INVENTORY.md#r26-cents-pack) |
| Replay baseline | Completed, [#102](https://github.com/alepiaz/FourSouls/pull/102) | [Baseline](#current-verified-baseline) |
| R26 Chest variant and identity | Completed and certified, [#103](https://github.com/alepiaz/FourSouls/pull/103) | [Inventory](EFFECT_INVENTORY.md#r26-chest-variants) |
| Seven designs not ready, and Monster Manual | Retained. Chest (loot) completed, Pay To Play and Contract From Below first in NEXT, the others under the selection rule | [Readiness list](EFFECT_INVENTORY.md#other-designs) |
| Routing of 241 designs | Consolidated in the inventory. 46 unrouted IDs added | [Routing](EFFECT_INVENTORY.md#base-game-v2-delivery-routing) |
| R26 maps by missing capability | Consolidated in the inventory. Order stays here | [Maps](EFFECT_INVENTORY.md#remaining-designs-by-missing-capability) |
| R26 closure exit | Retained | [LATER](#r26--base-game-v2-closure) |
| R27 graphical client | Retained as alpha, beta and release. The interaction prototype moved ahead of the alpha, and a local web page joined the technology comparison | [NEXT](#r271--graphical-interaction-prototype), [LATER](#r2715--graphical-alpha) |
| R28 card reading and look-ahead | New, with the maintainer's approval. Split into R28.1–R28.3 in NEXT and R28.4 in LATER. The hand-written turn plan of the draft was dropped, because R28.3 covers it | [NEXT](#r281--table-facts-in-the-view), [LATER](#r284--longer-look-ahead) |
| Shared execution contracts and migration choice | Consolidated in IMPL_STATUS | [Contracts](IMPL_STATUS.md#shared-execution-contracts) |
| Dependency order and graph | Superseded | [Dependency map](#dependency-map-and-critical-path), [previous graph][prev-dep] |
| Engineering findings table | Superseded. The engine findings went to R17 and R20–R25, now delivered. Replay and research gaps stay under R18 and R19, group damage is completed | [Previous table][prev-find] |
| Test layers, regression gate and audit accounting | Consolidated. Generated command sequences moved to R18 | [Definition of Done](#definition-of-done), [generated sequences](#r1813--r186--failure-injection-and-generated-sequences), R26 closure |
| Open rules and assumptions | Retained | [Decisions](#decisions) |
| Status snapshots of 28 and 30 November | Removed as current status | [Baseline](#current-verified-baseline), [old snapshot][prev-snap] |
| Pytest and CI/CD plan, steps 1a–6c | Consolidated for status and order. 6c modified to follow 6a | [CI table](#engineering-quality-and-cicd) |

[prev]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md
[prev-status]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#status-at-a-glance
[prev-snap]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#historical-main-status-snapshot
[prev-s12]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-12--character-stats-and-ability-window
[prev-s13]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-13--monster-abilities--expansion-pack
[prev-s135]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-135--ability-architecture-refactoring
[prev-s14]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-14--combat-miss-on-stack--cancel
[prev-s145]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-145--stabilization--integration
[prev-cli]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#manual-cli-follow-up-and-acceptance
[prev-r25]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-25--continuous-effects--static-ability-layer
[prev-r27]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#sprint-27--player-vs-ai-interactive-graphical-client
[prev-dep]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#dependency-order
[prev-find]: https://github.com/alepiaz/FourSouls/blob/d594306d673b98e6244fca9a09bcd732e187e634/ROADMAP.md#verification-of-engineering-findings-and-release-acceptance
