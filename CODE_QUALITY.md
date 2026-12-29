# Engineering checks

Baseline `9954c476a638481cb278c797da417e5ffc5d6085` is the R15 merge and was verified against live GitHub main. GitHub returned zero open PRs at the start of the checkpoint. The engineering checkpoint adds tooling, mechanical formatting, a frozen default named at module scope, removal of unused test imports, a public-command authorization regression, and diagnostic revision reporting tests. The new test exercises a guard already present in the engine.

## Dashboard

| Metric | Before checkpoint | After checkpoint | Gate or target |
|---|---:|---:|---|
| Ruff findings under the adopted rules | 420 | 382 | No new diagnostic fingerprints |
| Files requiring Ruff formatting | 118 | 0 | 0 |
| Pyright basic errors, 69 production modules | 191 | 191 | No new diagnostic fingerprints |
| Architecture import findings | 16 | 16 | No new findings |
| Executable line coverage | 4,403 / 4,935 (89.22%) | 4,407 / 4,936 (89.28%) | At least the exact checkpoint fraction |
| Branch coverage | 1,113 / 1,528 (72.84%) | 1,114 / 1,528 (72.91%) | At least the exact checkpoint fraction |
| Peak cyclomatic complexity, Radon | 78 | 78 | Functions above 10 may stay at or below their recorded score |
| Peak cognitive complexity, complexipy | 176 | 176 | Reported by function, advisory |
| Cross-file duplicated statement windows | 1 | 1 | At most 1 |
| Radon module maintainability grades | 68 A, 1 B | 68 A, 1 B | Track outliers and use function metrics alongside grades |
| Reliability evidence | 742 passed, 1 skipped. 6/7 mutants detected | 745 passed, 1 skipped. 7/7 mutants detected | Tests and fixed seed replay pass |
| Bandit production findings | 33 low, 0 medium/high | 33 low, 0 medium/high | No new fingerprint at any severity |
| Vulnerable installed dependencies | 6 advisories, all in pip 25.0.1 | 0 after upgrade to pip 26.2.2 | Zero known advisories in audit environment |
| Gitleaks | 0 findings in 136 commits | 0 findings in the local checkpoint history scan | 0 redacted findings |
| Advisory local AI-assisted rubric score | 69.5 / 100 | 71.5 / 100 | Human disposition of findings |
| Technical debt | 10 ranked items scoped below | 10 tracked, ordinary actor test gap closed | Resolve confirmed P0 before further gameplay |

Radon counted 9,204 physical Python lines and 6,878 source lines in production (including agents) before the engineering checkpoint. After formatting and the frozen default cleanup, it counted 10,526 and 8,060. Tests went from 13,790 physical lines and 9,810 source lines to 15,039 and 10,843. Ruff line wrapping accounts for most of the growth. Raw line counts and Radon's line-sensitive maintainability index move with formatter layout. The top cyclomatic and cognitive scores and the AST duplication result stayed equal.

Selected baseline audit results were obtained by applying the final analysis configuration to a Git archive of the baseline source. The initial exploratory Ruff sweep found 859 diagnostics with wider families including complexity, magic constants and exception message style. That sweep and the configured comparison answer different questions. An initial ad hoc Pyright invocation reported 194 rather than 191 because the comparable run fixes the language target at 3.11. The 191 include 100 attribute access and 43 optional member diagnostics. Mypy 1.16.1 in its default mode reported 149 errors across 25 files. Counts depend on rule defaults and are evidence about the contracts each checker exposed.

## Tool choices and coverage

- **Ruff 0.11.13.** Use E4/E7/E9, F, W, I, B, UP, SIM, C4, RUF and PERF, plus TRY002/TRY400. The pinned Python 3.12 target matches the supported version. C90 and PL complexity overlap with measured function complexity. PLR2004 was especially noisy in card-value assertions. Broad TRY003 flagged ordinary exception messages. UP038 can recommend a runtime union for `isinstance` where a tuple is already clear. Formatter scope includes production, tests and quality scripts.
- **Pyright 1.1.402.** Basic mode surfaces unsafe optional access and interface mismatches in command, state, roll and effect paths. Examples include nullable zones, return types that declare `Effect` while producing a roll adapter, and unparameterized legal actions. It works with the project's Pydantic models and dataclasses without a custom plugin. Mypy is a viable alternative and would add overlapping diagnostics. Basic mode and existing targeted type ignores limit what the counts say about missing annotations, `Any` and casts.
- **Architecture.** The AST checker enforces static imports in both branches and local scopes. Ruleset, engine, card and model modules may not add imports from CLI or agents. Model modules may not add imports from engine, rulesets or card registries. Sixteen current imported names remain listed in the ratchet. Direct imports include the seven `actions.py` references to CLI rendering and `abilities.py` imports of engine events. The lazy combat → dice → combat edge defers part of the cycle, and the actions/render pair includes a type-only reverse edge. Dynamic imports and privilege at runtime require review. Import Linter would help with transitive contracts after existing dependencies are untangled. The current rules use the same AST that feeds duplication analysis.
- **Local quality reports.** Radon 6.0.1 gives raw sizes, cyclomatic scores and maintainability indices. Complexipy 9.0.0 measures cognitive complexity, including nesting. Duplication uses exact AST matches for three adjacent statements containing at least 50 AST nodes across files. The one match is in the combat and economy bots. This method ignores layout and comments and misses renamed or differently structured clones. Xenon would gate the same Radon measurements already collected. Pylint would overlap with Ruff and Pyright. Vulture 2.14 emitted 58 baseline candidates, including YAML/registry-facing symbols and Pydantic settings. These are leads requiring callers and registry inspection. No dead gameplay code was removed based on Vulture output.
- **Sonar options.** SonarQube Cloud offers free analysis for open-source projects and PR feedback under qualifying plans. It requires connected repository access and hosted analysis. Community Build can run on infrastructure we maintain and offers main-branch analysis. Sonar positions PR analysis for Developer Edition or higher on self-managed deployments. The local tools plus uploaded GitHub artifacts are the primary solution. There is no Sonar reliability grade, remediation-time estimate, or proprietary technical-debt rating for this run. [Sonar open-source options](https://www.sonarsource.com/open-source/) · [Sonar PR analysis](https://www.sonarsource.com/resources/library/improve-your-devops-pipeline/)
- **Security.** Bandit 1.8.5 reported 29 uses of production asserts, a seeded RNG and three subprocess-related warnings in diagnostics. The RNG is intentional for simulation. The Git command uses fixed arguments and no shell. Executable search path and asserts disabled under optimized Python are real limitations. The scripts use argument vectors without a shell. Scans include the two quality scripts, with four additional low-severity subprocess flags. Pip-audit 2.9.0 checks installed packages against live advisories. Its local editable project record is skipped because it has no public package record. Dependency results are a point-in-time snapshot. Gitleaks 8.24.3 scans Git history, redacts findings, and runs from a checksum-verified release binary. [Gitleaks release](https://github.com/gitleaks/gitleaks/releases/tag/v8.24.3)

Coverage is from pytest 9.2.0, pytest-cov 6.2.1 and Coverage.py 7.17.5, with default tool exclusions and existing source pragmas. Production and agents are included. Tests, quality scripts and YAML are outside the coverage denominator. The measured environment resolved PyYAML 6.0.4 and Pydantic 2.14.4. Tool versions and diagnostic locations are recorded in the CI reports.

| Path | Covered lines | Covered branches | Review focus |
|---|---:|---:|---|
| Engine game loop | 358 / 375 | 134 / 154 | `step`, stack selection, exceptional continuation transitions |
| Ability engine | 151 / 156 | 39 / 44 | Decision authorization, stale choices, trigger queue |
| Continuation | 163 / 174 | 40 / 48 | Reentry, invalid results and once-only resumption |
| Target resolver | 92 / 120 | 47 / 72 | Stale instances and effect-specific eligibility |
| Dice and model rolls | 174 / 183 | 37 / 46 | Finalization and cancellation of pending rolls |
| Combat and death cleanup | 288 / 298 | 96 / 106 | Reward bounds, physical destinations and lethal timing |
| Event dispatcher | 55 / 69 | 17 / 28 | Duplicate/stale subscriptions and nested delivery |
| Zones and conservation | 191 / 200 | 84 / 92 | Deck bounds, identity, movement and physical counts |

## Ranked hotspots and tracked debt

Among modules with at least 50 source lines, commands (MI 100), shop (77.8) and loot (76.4) rank highest. Priority (63.9) and turn (66.3) are acceptable in this review given their focused roles. Target resolution (25.6), continuation (23.5), and ability dispatch (27.5) warrant focused work. The central referee, rules legality and combat changes deserve the closest review because mistakes cross phase, priority or resource boundaries. Size and complexity trigger inspection. The failure scenarios and tests determine priority.

| Rank and priority | Location and evidence | Consequence and follow-up | Owner and effort |
|---|---|---|---|
| 1 P1 | [legality.py](foursouls/rulesets/common/legality.py#L42), `legal_commands`, 223 lines, CC 78, cognitive 176 | Cross-product of attack restrictions, priority and phase makes changes easy to omit. Keep one command producer and test forced attacks, replacement defenders and declaration timing through public commands. | R23.4 and R25.3, large |
| 2 P1 | [game_loop.py](foursouls/engine/game_loop.py#L347), `step` CC 23 and `_drive_sequence` CC 24 / cognitive 38, module MI 13.0 | A command can cross a decision, child stack and end-of-priority boundary. Preserve exact-once transitions and explicit outcomes when adding interruption types. | R23.3–5 and R24.3, large |
| 3 P1 | [combat.py](foursouls/rulesets/common/combat.py#L511), `_do_resolve_monster_death`, 160 lines, CC 19 and cognitive 24 | Rewards, death triggers and refill share a synchronous path. An added interruption could resume at the wrong boundary or lose a physical destination. Add an integrated reward/decision/refill scenario when the staged provider lands. | R24.3–5, large |
| 4 P1 | [target_resolver.py](foursouls/engine/target_resolver.py#L112), `resolve`, CC 35, cognitive 36 and module branch coverage 47/72 | A missing selector or stale incarnation predicate can surface an invalid command. Reuse live eligibility and test producer/consumer agreement across each new target kind. | R16.3–7 and R20.1 movement, medium |
| 5 P1 | [ability_handlers.py](foursouls/cards/ability_handlers.py) and [actions.py](foursouls/engine/actions.py), Pyright diagnostics on effects, optional state and command types | Incompatible effect return protocols and untyped collections can hide unsupported adapters. Narrow interfaces at their boundary and add a public roll/decision regression per changed producer. | Typing work alongside R16/R23 consumers, medium |
| 6 P1 | [actions.py](foursouls/engine/actions.py) and [combat_bot.py](agents/combat_bot.py), CLI imports inside action builders and trusted policy reads of mutable Game | CLI metadata and hidden-state access couple clients to referee internals. Preserve current consumers while introducing the viewer-safe boundary and noninterference tests. **Resolved since:** the CLI imports are gone and the bots read an `Observation`. | R17, large |
| 7 P1 | [condition_evaluator.py](foursouls/engine/condition_evaluator.py) / [abilities.py](foursouls/model/abilities.py#L9), model imports engine event types | Generic data models rely on engine delivery details. Move ownership only when adding the shared timing contract and preserve event names, controller snapshots and dispatch order. | R23.3–5, medium |
| 8 P2 | [event_dispatcher.py](foursouls/engine/event_dispatcher.py), 17/28 branches covered, subscribe CC 12 | Missing duplicate and stale-registration cases can allow unexpected deliveries on zone replacement. Extend lifecycle tests with ordinary public movement as the producer. | R20.1 and R23.6, medium |
| 9 P2 | [diagnostics.py](foursouls/diagnostics.py#L149), `run_seed` CC 40 / cognitive 46 | Simulation orchestration, classification and reporting share failure handling. Preserve the exact trace and error evidence when extracting common batch behavior. **Since then:** trace recording is separate, and the score is CC 36. | R18.1–3 and R18.6, medium |
| 10 P2 | [combat_bot.py](agents/combat_bot.py#L32) and [economy_bot.py](agents/economy_bot.py#L33), one duplicate statement window | Shared policy fallback can drift while preference ordering should remain policy-specific. Compare legal fallback choices before consolidating. | R17/R19 policy migration, small |

Inspect low-priority lint debt in the reports as files are opened for roadmap work. The frozen condition state and duplicate unused imports were suitable local cleanups. Existing typed cost and target APIs were kept. The engineering checkpoint identified an authorization **test gap** and no confirmed new production P0 in the measured scope. The actor mutation exposed a gap in tests of the existing authorization guard.

## AI review and mutation calibration

| Candidate | Availability, access and data handling | Disposition |
|---|---|---|
| CodeRabbit | GitHub App with repository read and PR write permissions for inline reviews. The vendor advertises free open-source use, paid plans and optional storage controls. [FAQ](https://www.coderabbit.ai/FAQ) · [Privacy policy](https://www.coderabbit.ai/privacy-policy) | First external pilot candidate if the maintainer authorizes repository access |
| GitHub Copilot Code Review | GitHub-native for eligible users and repositories, including public repositories subject to account settings. Copilot Free lacks code review. Recent estimates average US$0.25/1.50/10 per Lite/Balanced/Max review, plus applicable Actions minutes. Individual plan inputs may be used for training unless opted out. Business and Enterprise data has different terms. [Billing](https://docs.github.com/en/copilot/reference/copilot-billing/models-and-pricing) · [User data controls](https://docs.github.com/en/copilot/how-tos/manage-your-account/manage-policies) | Consider with verified license and budget |
| Qodo | GitHub repository install for automated PR review. Qualifying open-source projects can apply for free access. Vendor lists Pro Team pricing from US$30 and custom Enterprise options, with strict retention claims and on-prem availability on Enterprise. Confirm exact GitHub permissions and account terms before any pilot. [Plans and terms](https://www.qodo.ai/pricing/) | Consider when repository-wide context or enterprise controls justify setup |
| Local AI-assisted review plus maintainer review | Apply the same repository rubric to the local diff and validate findings with tools and tests. | Primary workflow for this checkpoint |

No external reviewer was installed or given repository access. The table compares product terms. Blind comparative hit, miss and false-positive rates require authorized review runs on identical inputs. The local review saw the test setup and expected outcomes and does not qualify as a blind benchmark.

Local advisory scores in rubric order were `8, 6, 6, 7, 9, 5, 6, 7` before and `8, 6, 6, 8, 9, 5, 6, 8` after. Correctness and determinism reflect the replay and public scenarios, with pending roadmap gaps. Architecture and maintainability reflect the static imports and ranked complexity. Test quality increased after the wrong-actor regression killed a surviving mutant. Type safety reflects the 191 diagnostic errors and intentional legacy boundaries. Bounded execution supports the resource score, with throughput and memory scaling yet to be measured. The clean dependency and baseline secret scan plus source gates improved security evidence. [Review rubric and calibration protocol](CODE_REVIEW.md)

Mutmut is useful for broader generated experiments on a suitable runner. Its fork-based workflow and generated search are unnecessary for reproducing the specified defects on Windows, seven at that time. The checked-in focused runner compiles each patch in an isolated copy, executes an unmodified clean control, and saves pytest evidence per mutation. The reversed hit, skipped live target check, changed reward, repeated child result, missing dead-monster discard and duplicate roll notification failed tests before remediation. Removing explicit actor verification survived because decision tests reached a second owner check. The new public regression submits an otherwise legal priority pass from the wrong seat, verifies the full snapshot including RNG and log is preserved, then submits the same command as the owner. That mutation now fails at the new assertion. [Mutmut documentation](https://mutmut.readthedocs.io/en/latest/)

## Reproduce and verify

Full engineering checks run on a delivery candidate or on request. CI also runs
the full runner, dependency audit and history secret scan. The quality runner
includes pytest with coverage for its Python interpreter.

In CI that pass uses two pytest-xdist 3.8.0 workers, through `PYTEST_ADDOPTS: -n 2` in the
[quality workflow](.github/workflows/quality.yml). Locally the runner stays serial, unless
you set the same variable. The covered lines and branches are the same in both modes
([measurements](docs/PYTEST_CICD_ROADMAP.md#esito-del-passaggio-di-copertura-in-parallelo)).
The `pytest` job of the Tests workflow runs the suite in series, as the reference.

The runner compares the static results with the ratchet before pytest, format included. When one
fails, it lists every static failure and stops, so that run measures no coverage. A file in
`foursouls`, `agents` or `tests` that does not parse stops it at once, with only that error. In CI the
Tests workflow still runs the suite. The coverage is compared after pytest.

Local Git hooks are optional. If you have configured
`git config --local core.hooksPath .githooks`, set
`FOURSOULS_GIT_CHECKS=1` in the environment to enable them. The pre-commit
hook runs Ruff lint and format on the staged tree. The pre-push hook checks
each distinct outgoing commit tip with the full runner. Hook snapshots discard
generated reports. The commands below retain reports locally.

```bash
python -m pip install --upgrade "pip>=26.2.2"
python -m pip install -e ".[dev,quality]"
python scripts/quality.py
python scripts/card_coverage.py
python -m pip_audit --local --format json --output reports/dependency-audit.json
python scripts/mutation_review.py
python -m pytest tests/acceptance/test_dice_on_stack.py tests/acceptance/test_player_decisions.py tests/unit/test_continuation.py
python -m foursouls.diagnostics --output diagnostic-report
python -m foursouls.diagnostics --panel scoring --output scoring-report
```

### Card coverage

```bash
python scripts/card_coverage.py
```

It prints how many of the 287 Base Game V2 designs are [complete](ROADMAP.md#definition-of-done),
the designs in the game that are not, with the reason, and the designs that are not in the game.
It fails when [the list](scripts/base-game-v2.yaml) is wrong. The suite makes the same checks.

When a PR changes a card, change its design in the list:

| Case | Entry |
|---|---|
| Not in the game | `b2-example:` |
| In the game, not complete | `card:` with its card ID, and `gap:` with the reason in one sentence |
| Complete | `card:`, and `tests:` with the tests in `tests/acceptance` that cover its printed abilities, stats and rewards |

Add a complete design also to `BASE_GAME_V2_TRIAL` in [profiles.py](foursouls/profiles.py), the
[trial deck](IMPL_STATUS.md#r26-trial-deck), with a sentence for each ability. A test fails while
the two lists differ. Only a starting item waits, until its character is complete. The maintainer chooses the copies of a loot card.

Then write the new count in `complete:`. The check fails when that number is higher or lower than
the designs that count, so a card cannot be lost unseen. Lower it only with the reason in the PR.
A registered card that is none of the 287 designs goes under `outside:`, with its edition.

The check sees that a test function exists. It does not see whether that test covers the card, is
skipped, or lost the one case that uses the card. To find out, change a printed number or remove a
condition in the card data and run the tests of that design: one of them must fail.

### Package check

The [Package workflow](.github/workflows/package.yml) runs on every PR and on `main`. It
builds a wheel from the commit under review, installs it in a new environment outside
the checkout and runs [check_package.py](scripts/check_package.py) there:

1. The wheel has the same files as `foursouls` and `agents` in the checkout, and the
   installation has the same files as the wheel.
2. Every module is imported, and none comes from outside the installation.
3. The CLI starts with two people, and with a person and a bot.
4. The 20 games of the fixed panel match [the expected values](foursouls/data/fixed_panel.json)
   in the wheel. They are played once each, in four processes. The `fixed-panel` job of
   the Tests workflow still runs the whole panel in series, with its replay.

The first problem stops the job before the upload, so the `tested-wheel` artifact always
passed. A second job downloads it and compares its SHA-256 with the tested one. Nothing
is published outside GitHub.

To repeat it, start from the repository root. Remove `build` first, because setuptools
reuses it and can put deleted files in the new wheel:

```bash
rm -rf build dist
python -m pip wheel --no-deps --wheel-dir dist .
OUTSIDE=$(mktemp -d)
python -m venv "$OUTSIDE/clean"
"$OUTSIDE/clean/bin/python" -m pip install dist/*.whl
REPOSITORY=$PWD
(cd "$OUTSIDE" && clean/bin/python "$REPOSITORY/scripts/check_package.py" "$REPOSITORY"/dist/*.whl)
```

On Windows the folder is `clean/Scripts` instead of `clean/bin`.

### Night checks

[night.yml](.github/workflows/night.yml) runs the long checks on `main` every night, so a
delivery does not wait for them (maintainer directive, 2026-12-28). It can also be started
by hand from the Actions page. In a PR it runs only when the workflow itself changes, and it
is not a required check.

| Job | What it does | What fails |
|---|---|---|
| `mutations` | The [mutation review](#mutation-review) | A defect that no test notices |
| `games` | 1,000 new games for each of four pairs of profile and bots, with card conservation | A game that ends in an error |
| `games`, second step | The first 50 games again in a new process | A different result |
| `page` | 40 whole games in the page, in Chromium, by keyboard, against the bot, and the first one again. Then it audits its own dependencies | The page shows something else than the server sent, a console error, a game without a winner, a different result, or an audit finding |

The master seed is the date in UTC, such as `20261229`, so every night plays other games.
Games that reach the cap do not fail the job: their number is in the summary of the run. To
study a failure, take the index of the game from `games.jsonl` in the artifact, and play it
again with `python -m foursouls.batch run OUT --games 1 --start INDEX --master-seed SEED
--trace INDEX` and the same profile and policies.

The night checks do not insert defects in the code that changed that day: the mutation review
knows only its own list.

#### The page in a browser

[page_games.py](scripts/page_games.py) starts `python -m foursouls.gui`, fills the start of
the page and plays with digits, Tab, Enter, P, E and Esc until a player wins. The games
take the two decks in turn. Two games have the text cards, the next two have images, and so
on. The images are tiny files that the script writes in a temporary folder, for all cards but
two. The seed of game `N` is the master seed, of at most 12 digits,
followed by `N` in three digits, and it also decides every choice.

It compares each request of the page with the choice that it made: the name, seed, deck and
character of the start, then the revision and the number of the action. After each answer,
and after a card is picked or put back, it compares the page with what the server sent: the
places of the table and their order, the name of each card, its words or numbers and counters,
its depth, whether it is turned or is a soul, and its image. It compares each player: name,
flag, light, coins, hand count and soul total, which the souls under the character must add up
to. No image may fail to load. Each digit, number, coin and hand count and each won soul is
scrolled into the window, where nothing may hide it. It also compares
what a screen reader is told of a card (except where it is), which cards are lit and their
digit, the buttons and their texts, End turn and Pass, the dice, the titles and empty rows,
the story, the status, the hint, the warning and the end screen. It compares the
card details of each card that Tab passes, which must also have a mark of the focus. It also
looks for `undefined`, `null` and unfilled `{...}`, and the revision must move at every choice. It waits for the page, never
for a fixed time. A page that does not answer at all for 90 seconds ends the run.

It does not look at colours, sizes, the drawing of the icons, the animations or where the box
of the card details is, it never clicks with a mouse, and it does not compare the headings
beside the table and the line of keys. It lets a story run only until its first line, then
shows the rest at once. It runs one browser on one system.

A failure prints the reason, the last choice, the console errors, the text of the page and
the command that repeats that game. The artifact `night-page` holds the same text and a
screenshot, `failure.png`. A page that does not answer gives no text and no screenshot. An
error of [scene.js](foursouls/gui/page/scene.js) after a choice is in the console errors, and
the page says that it cannot show the game. "The game does not answer" means that no answer
came from the program.

To run it on your computer:

```
python -m pip install -e ".[browser]"
python -m playwright install chromium
python scripts/page_games.py
```

`--channel msedge` or `--channel chrome` uses a browser that is already installed, without
the second command. `--games`, `--master-seed` and `--only N` choose the games. The script
is not part of the pytest suite, so the suite needs no browser. Without one, the script
fails; it never skips.

No check of a PR runs the script of the page. So a PR that changes `foursouls/gui/` runs
this command on its candidate before the merge (maintainer decision, 2026-12-29).

### Mutation review

`python scripts/mutation_review.py` inserts 26 known defects, one at a time, and
checks that a focused group of tests fails for each. Every defect gets its own copy
of the code, so the checkout is never edited. It runs every
night, not on a PR. See [Night checks](#night-checks).

| Outcome | Meaning |
|---|---|
| `killed` | A test failed. The report names the first one. |
| `survived` | All tests passed. Study the defect: a test is missing, or the defect no longer changes the behavior. |
| `timeout` | No test had failed when the 90 seconds ran out. |
| `error` | Pytest stopped for another reason, such as an import error or a broken fixture. |

Only `killed` is a detection, and the command fails on any other outcome. The same
tests also run on unchanged code before and after the defects. If either run does not
pass, the review stops without a result. The outcomes are in
`reports/mutations/outcomes.json`, with one log for each run.

A failure inside a test counts as a detection whatever caused it, so check that the
named test fits the defect.

[test_mutation_review.py](tests/unit/test_mutation_review.py) runs in the normal suite
and in CI. It fails when the text of a target is not in its file exactly once. Whoever
moves that code updates the target in the same PR and keeps the defect that it was
written to simulate, not an easier one.

**Result on 24 December 2026.** All 26 defects were killed on Python 3.12 and both
unchanged runs passed. Seven targets had stopped matching when the code moved. One of
them, `bind_group_at_placement`, matched two cards and now names Cursed Gaper, the only
one that existed when it was written.

The quality runner compares against [the reviewed ratchet](scripts/quality-baseline.json). Fingerprints combine path, rule, message and trimmed source line and keep occurrence counts. When a legacy finding is removed, shrink its entry. A legitimate change to an existing reported line can require explicit review of the corresponding fingerprint. Increasing a floor's tolerance requires an evidence-backed review. The coverage floor uses exact integer fractions. The first Linux run covered one fewer line because GitHub sets GITHUB_SHA. Tests now cover the hosted revision, local Git fallback and missing Git explicitly. The duplication gate records the observed post-format count. CI separates deterministic static and coverage jobs from live dependency and history checks. Pytest and the diagnostic panel run on Python 3.12, the only supported version since [PR #84](https://github.com/alepiaz/FourSouls/pull/84). Branch protection and external review settings are maintainer-owned.

The fixed 20-seed panel used two combat-policy seats, the default demo, conservation, and a 4,000-command cap. Local 3.11.18 and 3.12.14 runs each had 20 wins, 23,993 commands and zero caps, errors or replay divergences. Per-seed command counts, ordered command/event trace hashes and final-state digests matched the actual pre-checkpoint report. SHA-256 over the compact JSON list of `(seed, commands, trace_sha256, final_sha256)` rows was `42766b9e8f86ac2bbb5fd8d55fd5a0d2e471057c1bf135fbe4a46790c6f72c36`. The R15/R23 focused suite passed 43 tests after the engineering checkpoint. No production gameplay correction changed traces.

For comparable historical measurements, archive the baseline revision into a separate directory and copy the quality configuration and analysis scripts into it. Run the same tool versions and call `static_checks()` and `coverage_bands()` from that copy to obtain historical evidence without enforcing post-checkpoint thresholds. Run gameplay diagnostics from the baseline tree with the same interpreter and dependency versions, then compare the per-seed fields above. No generated diagnostics belong in Git, except the expected values of the [fixed panel](IMPL_STATUS.md#expected-values-of-the-fixed-panel) and of the [scoring panel](IMPL_STATUS.md#second-panel-with-the-scoring-bot).

## R16.3–7 verification

Local Python 3.11.18 and 3.12.14 each passed 772 tests with one existing skip. Compared with main at `79e5d21`, all 20 per-seed command counts and final-state digests matched. The raw trace digests changed because the initial stack snapshot serializes the new `virtual_loot: false` field. An isolated diagnostic rerun that omitted this default field matched all 20 baseline trace hashes. The two current interpreter runs matched each other directly. Each run recorded 20 wins, 23,993 commands and zero caps, errors or replay divergences. The focused three-seed cancellation panel also repeats identical ordered commands and events.

The engineering runner passed locally with 4,540/5,075 executable lines and 1,152/1,568 branches covered. Ruff reported 354 existing findings and Pyright reported 183 existing errors. The ratchet removes 37 eliminated fingerprints across lint, types and imports. Coverage floors, complexity limits and the duplication cap retain their checkpoint values. Bandit and the local Gitleaks scans passed, and pip-audit reported no known vulnerabilities. The focused mutation runner killed all 14 mutants, including the seven new cancellation and paid-activation mutations. The corrected event-target acceptance failed on the merged baseline at the assertion that Butter Bean! must not offer the event.

Local review traced authorization, cost commitment, exact stack occurrence, source movement and physical disposition through public commands. The old target scope and divergent conservation classification were corrected and are covered by acceptance tests. The declarative adapter still uses legacy callable effect factories. The fixed panel checks boundedness and replay. Dedicated throughput and memory benchmarks were outside the verification. The CLI smoke test rendered the legal-action menu and quit with Python UTF-8 mode enabled for redirected Windows output. Independent PR review is separate from this local review.

## R23.5 verification

The merged baseline was main at 51a75ff. Its GitHub Actions test matrix and engineering quality workflow succeeded. Local Python 3.11.18 and 3.12.14 passed 782 tests with one existing skip. The focused listener panel repeats the same authorized commands, events and modifier identities across two runs. It covers an off-turn modified non-attack roll, an attack roll, two physical Gaper listeners, an item activation, and turn expiry. Separate public scenarios verify loot-, item-, and monster-event-sourced non-attack rolls.

Both current diagnostic runs matched across interpreters. Each used the fixed 20 seeds, two combat-policy seats, conservation checks and a 4,000-command cap. Each recorded 20 wins, 25,154 commands, and zero errors, caps or replay divergences. Main recorded 23,993 commands with the same win total. Per-seed command counts changed at seeds 3, 4, 10, 12, 14, 16, 18 and 19. Winners changed at 16 and 19. All traces and final-state digests include physical card identities and reflect the demo substitution. A control run using the new engine and restoring ordinary Gaper at the same physical deck position matched every baseline trace, command count, winner and final-state digest.

Engineering checks passed locally. The ratchet removes 18 eliminated finding occurrences from type annotations, import ordering, and replacement of an assert in resolution-choice handling. Coverage floors, complexity limits and the duplicate-window cap retain their existing values. The dependency advisory scan, Bandit and Gitleaks passed. The clean mutation control passed and all 22 mutants were killed, including the eight new listener, binding and expiry cases. The CLI opened a demo, rendered legal actions, and quit.

Local review traced finalization, command boundaries, captured roles, source retirement, beneficiary identity and cleanup. It found that group bindings and choices must preserve declaration order through continuation results. The sequence now retains each binding at its instruction index. Multiple simultaneous triggers still use the legacy queue and priority behavior pending R23.3. Independent PR review remains a delivery gate.

## R17.2–3 early viewer and CLI verification

Main at ae9d500 includes the roadmap reconciliation from PR #22. Local engineering checks and the full suite passed on Python 3.11.18 and 3.12.14, with 789 tests passing and one existing skip on each. The existing coverage floors, complexity limits and duplication cap stay in force. The ratchet removes 64 eliminated finding occurrences after the policy and CLI migration. The policy consolidation removed the duplicate statement window.

The fixed demo panel used the same two seats, combat policy, seeds 0–19 and 4,000-command cap. Both interpreters matched every merged-baseline command trace, final state, winner and command count. Each ran 25,154 commands with 20 wins, zero errors or caps, conservation checked and zero replay divergences.

The CLI acceptance exercises exact command leaves, hands and hidden draws, optional response windows, a paid response over a pending roll, delegated ownership, stale targets, modifier visibility and reward display. The menu-driven grouped loot play matches a direct public command at both the command and subsequent snapshot boundaries. Inspection and back navigation preserve the RNG, events and active bindings. The CLI smoke test also exercised inspection, back and quit. Dependency audits on both interpreters and the repository history scan passed. The mutation runner caught all 25 defects, including private draw disclosure, skipping meaningful priority, and collapsing equivalent physical copies.

## R23.3 verification

Local Python 3.11.18 and 3.12.14 each passed 815 tests with one existing skip. Both fixed panels matched the R20.1 merge tree for every seed's command count, winner, trace hash and final-state digest. Each panel recorded 20 wins in 24,249 commands with no errors, caps or replay divergences.

The engineering runner passed with 5,488/5,891 lines and 1,403/1,770 branches covered. The existing ratchet applies without edits. Bandit, the dependency audit and Gitleaks passed. The mutation control passed and all 26 existing mutants were killed. The CLI rendered the demo menu and quit.

Local review followed the dispatcher, captured roles, public ordering commands, stack placement and resolution. The mixed-group test proves active-first placement, an off-turn selection, the reverse resolution order and survival after a source retires before placement. The source-only Bony test verifies the printed stat changes for both copies. Repeated off-turn roll scenarios compare the exact commands, events and modifier identities. There are no open critical findings from the local review. Hosted CI and maintainer review are tracked on the PR.
