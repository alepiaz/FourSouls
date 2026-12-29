# Four Souls Python Engine

[![Tests](https://github.com/alepiaz/FourSouls/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/alepiaz/FourSouls/actions/workflows/tests.yml)

A Python implementation of **The Binding of Isaac: Four Souls** focused on one long-term question:

> Can we demonstrate, with actual gameplay and statistics, that some cards are so strong that they produce a measurable advantage?

This project is not just a playable clone. It is a **rules-driven simulation environment** whose end goal is to support:

- accurate game execution,
- reproducible automated matches,
- AI / strategy bots,
- reinforcement learning experiments,
- and statistical analysis of card strength, balance, and meta impact.

---

## How to run

### Requirements

- Python 3.12 (tested in GitHub Actions)

### Install

```bash
python -m pip install -e ".[dev]"
```

This installs the `foursouls` package in editable mode along with `pytest`.

### Run the tests

```bash
python -m pytest
```

Run the smoke subset for game setup, turn progression, and the terminal UI.

```bash
python -m pytest -m smoke
```

### Run the fixed demo diagnostics

```bash
python -m foursouls.diagnostics --output diagnostic-report
```

The diagnostic replays seeds 0–19 twice with two combat-policy seats and a 4,000-command cap per game. It writes per-seed outcomes and replay evidence to `diagnostic-report/report.json`. The command fails if a game differs from [its expected values](foursouls/data/fixed_panel.json), and names the first seed that changed. A run with other seeds, another cap or another profile is not compared. [How to update the values](IMPL_STATUS.md#expected-values-of-the-fixed-panel). `--profile ID` selects a [game profile](foursouls/profiles.py). The fixed panel uses the default, `mixed-edition-demo`, where players start with 0¢. Compare runs of `mixed-edition-demo-3c`, which has the same decks and seats but starts with 3¢, only with each other.

`--panel scoring` plays the [second panel](IMPL_STATUS.md#second-panel-with-the-scoring-bot) instead: ten games in which the scoring bot buys, uses items and plays loot, compared with [their own values](foursouls/data/scoring_panel.json).

### Run a batch of games

```bash
python -m foursouls.batch run reports/a --games 50 --policies combat economy
python -m foursouls.batch run reports/b --games 50 --start 50 --policies combat economy
python -m foursouls.batch merge reports/all reports/a reports/b
```

The first two commands play games 0–49 and 50–99 of the same batch, at the same time if you like. The third joins them into the files that one batch of 100 games would give. `--policies` takes one name for each seat, in seat order: `combat`, `economy`, `pass` or `scoring`. `games.jsonl` has one line for each game and `batch.json` has the configuration and the totals. `--trace N` also saves game N, which `python -m foursouls.scenario replay` can check. `--measure` also writes `performance.json` with the speed and peak memory of the run. `--exposure` also writes `exposure.json`, which says how often each card was [offered, obtained and used](IMPL_STATUS.md#r19-exposure-pilot). [How it works](IMPL_STATUS.md#r1813-and-r186-batch-runs)

### Play interactively (CLI)

```bash
python -m foursouls.cli
```

You will be prompted for the cards, the number of players, the name of each one and who plays that seat, and an RNG seed. Type the name of a [bot](#available-bots) without `_bot`, or press Enter for a person. At least one seat is a person. At a table with bots, [the text on screen is a little different](IMPL_STATUS.md#r17-bot-seats-in-the-cli). The board is rendered in the terminal after each action and you pick moves from a numbered menu. Each player starts with three loot cards and 3¢. There are two decks:

- **Demo deck** (`mixed-edition-demo-3c`), the default: a deliberately small, non-official card distribution with registered loot, monsters and functional non-eternal treasures.
- **[Base Game V2 trial deck](IMPL_STATUS.md#r26-trial-deck)** (`base-game-v2-trial`): only complete cards, 121 of the 287 of the set. Each person chooses a character: Isaac, Maggy, Judas, Lilith or Eve.

Several rules remain incomplete.

The game saves itself at the end of every turn and when you quit. The program names the file, in the `.foursouls/saves` folder of your home folder, and shows this command when you leave. Continue with the same version of the code:

```bash
python -m foursouls.cli --load FILE
```

A continued game goes on saving to the same file. If the window closes, continue from the file you loaded or, for a new game, from the file of that folder that changed last. During the first turn of a new game there is no file yet, so the file that changed last belongs to another game. The file reveals the hidden cards, so do not open it during a game. The game never deletes a save. [What it holds and when it is refused](IMPL_STATUS.md#r17-and-r186-save-and-resume)

### Play in the browser

```bash
python -m foursouls.gui
```

One person plays a whole game against the scoring bot. The page asks for a name, one of the two decks, your character in the trial deck, and a seed. The name and the seed can stay empty: an empty seed is chosen at random. At the end it shows the winner and the seed, and can start a new game. The program runs in the terminal and the page only draws the game. It needs no other package.

The cards are drawn as text. To see their images, name a folder that holds them:

```bash
python -m foursouls.gui --images FOLDER
```

The game has no images and never downloads any. The folder needs a file `manifest.csv` with a column `id`, such as `b2-jawbone`, and a column `percorso`, the path of the image from the folder. The images are PNG, JPEG or WebP files. The backs of the decks are `back-loot`, `back-treasure` and `back-monster`. A card without an image stays in the game on a blank card with its name, and the program lists these cards when it starts. The folder may also hold a font for the numbers written on the cards, as `font/numbers.ttf`. It is not part of the project, and without it the page uses a font of your system. [Which cards have an ID](IMPL_STATUS.md#r272-3-the-card-images-in-the-page)

The game is not saved. You can close the page and open its link again, but Ctrl+C in the terminal ends the game. `--seed N` fills in the seed of the first game. `--two-people` gives one link for each seat instead of the bot, with the demo deck and without the start screen. Each link shows the hand of its seat. [How it works](IMPL_STATUS.md#r273-5-whole-game-in-the-page)

### Start a game from code

```python
from agents.scoring_bot import scoring_policy
from foursouls.cli.app import run
from foursouls.engine.rng import RNG
from foursouls.profiles import MIXED_EDITION_DEMO_3C, build_game

game = build_game(MIXED_EDITION_DEMO_3C, ["Alice", "Bob"], seed=42)
run(game, bots={"Bob": scoring_policy(RNG(1))})  # without bots, everyone is a person
```

`build_game` accepts a profile, player names and an integer seed for full reproducibility. With `characters=` you also give the character of each player, all different and from that profile. `build_demo_game` in `foursouls.cli.app` builds the 0¢ demo that the tests use.

### Available bots

Bots live in `agents/` and can be used to drive the game programmatically. Each policy receives the acting seat's `Observation`, with the same offered commands as the CLI and no hidden cards. They are test policies, not strong players. The combat bot never buys, activates items or plays loot in the fixed panel, so its games say nothing about card strength. The scoring bot does all of these.

| Bot | File | Behaviour |
|-----|------|-----------|
| `combat_bot` | `agents/combat_bot.py` | Always attacks when possible |
| `economy_bot` | `agents/economy_bot.py` | Prioritises buying and looting |
| `pass_bot` | `agents/pass_bot.py` | Always passes priority (useful in tests) |
| `scoring_bot` | `agents/scoring_bot.py` | Scores every offered command and takes the best: plays loot, buys, uses items and attacks. [How it decides](IMPL_STATUS.md#r19-scoring-policy) |

```python
from agents.combat_bot import choose_command

for _ in range(4_000):
    if game.game_over:
        break
    seat = game.acting_seat
    game.step(choose_command(game.observe(seat)), actor=seat)

print("won" if game.game_over else "command cap reached")
```

The scoring bot needs an RNG for each seat, to choose between equal offers. `scoring_policy(RNG(1))` returns the function to call instead of `choose_command`.

---

## Project vision

The final system should let us:

1. **Play the game manually**, including a graphical human vs AI client with real card artwork, and verify that the engine behaves like the real rules.
2. **Add cards incrementally** without rewriting the engine every time.
3. **Run automated games** between bots or AI agents.
4. **Collect statistics** on outcomes, card performance, and decision quality.
5. **Test hypotheses** such as:
   - Are some cards overpowered?
   - Do certain openings create unfair win rates?
   - Does going first matter?
   - Which strategies outperform others over large samples?

In short, this repository aims to become both:

- a **playable Four Souls engine**, and
- a **research / simulation platform** for balance and strategy analysis.

---

## Current project priority

The [roadmap](ROADMAP.md#now) lists the current tasks, their order and how to verify them. Two tracks run in parallel: reproducible simulation, and rules fidelity up to the full Base Game V2. The [engineering checks](CODE_QUALITY.md) apply to both.

For what each step waits for, see the [dependency map](ROADMAP.md#dependency-map-and-critical-path). The [capability inventory](EFFECT_INVENTORY.md) separates implemented primitives, demo wiring and verified card behavior. The [architecture notes](IMPL_STATUS.md) trace the real loading, choice and resolution paths. The [completed Base Game V2 audit](BASE_GAME_V2_AUDIT.md) covers 287 distinct designs against the Sprint 14 implementation merged into main at `c7e8ff7`.

Run the static checks, branch coverage, and maintainability reports with:

```bash
python -m pip install -e ".[dev,quality]"
python scripts/quality.py
```

---

## Core design goals

### 1. Rules-first engine
The engine should model the actual game structure as closely as practical:
- phases,
- priority,
- the stack,
- combat timing,
- triggered / activated abilities,
- purchases,
- death,
- rewards,
- and victory conditions.

### 2. Deterministic and testable
A seeded RNG and explicit state transitions are essential.
We want developers to be able to reproduce games, replay bugs, and write reliable tests.

### 3. Extensible card support
The engine should not be hardcoded around a tiny starter set forever.
It should be possible to add more loot, treasure, monsters, bosses, and events over time without breaking the whole architecture.

### 4. Human-playable and machine-playable
The same engine should support:
- CLI/manual play,
- scripted tests,
- bots,
- simulations,
- and an interactive [human vs AI graphical client (R27)](ROADMAP.md#r2715--graphical-alpha).

### 5. Observable
The engine should emit rich domain events so developers can:
- understand what happened,
- debug state changes,
- drive a UI,
- and later implement triggers and analysis tooling.

---

## Broad scope of the project

This project has three layers of scope.

### Layer 1 — Rules engine
The rules engine is the core of everything else.

It is responsible for:
- game setup,
- turn flow,
- phase progression,
- command legality,
- stack resolution,
- combat resolution,
- purchases,
- death and cleanup,
- card movement between zones,
- and victory detection.

This layer should remain independent from any specific UI.

### Layer 2 — Playability and developer tooling
This layer exists so humans can inspect and validate the engine.

It includes:
- CLI play,
- readable board rendering,
- legal action menus,
- debug-friendly event logs,
- deterministic seeds,
- acceptance tests,
- regression coverage,
- and the planned R27 graphical client: authentic edition-specific card artwork, an interactive board, visual card/effect states, stack/priority feedback, and replay/debug tooling.

This is the layer that lets contributors confirm:
> "Yes, the game is behaving correctly."

### Layer 3 — Simulation and analysis
Once the rules engine is stable enough, the project expands into research and evaluation.

This includes:
- simple strategy bots,
- stronger heuristic agents,
- reinforcement learning agents,
- tournament runners,
- batch simulations,
- telemetry,
- and statistics dashboards / exports.

This is the layer that lets us ask:
> "Is this card actually broken?"

---

## Broad rules model

This repository is not intended to replace the official rulebook, but developers need a shared mental model of the system the engine is trying to implement.

At a high level, Four Souls is modeled here as:

- a **turn-based multiplayer card game**,
- with **priority passing**,
- a **stack** for actions and effects,
- multiple **zones** (hands, decks, discard piles, board, shop, monster slots, etc.),
- and a game loop built around **setup**, **turn phases**, **actions**, **combat**, **death**, and **victory**.

### Broad gameplay structure

The rules model below is the delivery target. Combat damage from hits and misses goes on the stack, so players can respond to it. A player’s turn broadly follows this flow:

1. **Start Phase**
   - Start-of-turn effects occur.
   - The active player loots.
   - Priority and the stack may matter before the turn moves on.

2. **Action Phase**
   - Players may play loot cards.
   - Players may activate character and item abilities.
   - The active player may attack.
   - The active player may declare a purchase, then buy a shop item or the top card of the treasure deck.
   - Priority matters throughout.

3. **Combat / Stack interaction**
   - Attacks, rolls, damage, and deaths are not just "instant math."
   - They interact with stack timing and response windows.

4. **End Phase**
   - Cleanup and end-of-turn effects occur.
   - Healing / reset timing happens here according to the rules.
   - The next player becomes active.

### Main rules concepts developers should think in

#### Priority
In the current kernel, priority governs normal commands. A decision made while an effect resolves belongs to its owner, who may be a different player. See the [shared execution contracts](IMPL_STATUS.md#shared-execution-contracts).
When all players pass in sequence:
- the top of the stack resolves, or
- the game advances if nothing is on the stack and the phase allows it.

#### Stack
Most meaningful actions and effects should be modeled in a way that supports:
- responses,
- resolution order,
- and triggered consequences.

#### Commands and legality
The UI should not invent what is allowed.
The engine should expose what actions are legal based on:
- phase,
- active player,
- priority holder,
- combat state,
- taps / activations used,
- stack state,
- and card-specific rules.

With a pending choice, prompt the referee's `game.acting_seat`. Use
`game.get_legal_actions(actor=seat)` for the offered responses and pass the seat
from the trusted session to `game.step(action.command, actor=seat)`. See the
[decision lifecycle and execution context](IMPL_STATUS.md#r231-public-decisions-and-captured-context).

#### Zones
Cards and entities move between different areas:
- deck,
- hand,
- discard,
- shop,
- in-play items,
- monster slots,
- souls,
- and so on.

#### Deterministic randomness
Randomness is part of the game, but for testing and simulations it must be reproducible.

---

## What "rules accuracy" means in this project

Rules accuracy does **not** mean:

- every single card is already implemented,
- every edge case exists from day one,
- or the first playable version is full-fidelity.

Rules accuracy means the project is built so that:

1. the **core timing model** is correct,
2. the **state model** is explicit,
3. missing features can be added without undoing the architecture,
4. and developers can compare implementation behavior against the official rules.

The project can start with a narrow card set and still be "on the right track" if the underlying model is sound.

---

## Current development philosophy

This project is being built in vertical slices.

That means each sprint tries to deliver a playable, testable piece of the game rather than a huge incomplete abstraction layer.

Examples of slice-oriented progress:
- setup + turn flow,
- loot play + character abilities,
- shop,
- monsters + combat,
- CLI playability,
- event quality,
- then broader rule parity and more cards.

This approach helps us:
- validate architecture early,
- catch bad assumptions fast,
- and always keep the project in a runnable state.

---

## Long-term goals

The long-term end state is roughly:

### Fuller card coverage
Support a broad set of:
- loot,
- treasure,
- monsters,
- bosses,
- events,
- and other rule objects.

### Bot framework
Allow multiple styles of agents:
- random bots,
- simple scripted bots,
- heuristic strategy bots,
- and stronger search-based or learned agents.

### Reinforcement learning / training environment
Expose the engine in a way that makes it possible to train agents on:
- action selection,
- combat timing,
- resource usage,
- and broader strategic choices.

### Statistics and balance analysis
Support large batches of games and export data such as:
- win rates,
- descriptive card appearance vs win correlation (not a causal strength estimate),
- controlled card-strength comparisons with paired seeds, reversed seats, uncertainty and separately reported caps/errors,
- damage / reward efficiency,
- first-player advantage,
- matchup performance,
- and card-specific impact metrics.

This is the part that answers the original research question about "broken" cards.

---

## Non-goals for the current stage

At this stage, this project is **not** trying to prioritize:

- a polished production GUI ahead of the correctness gates (R27 adds an incremental client lane; early demo support does not require the full V2 catalog),
- complete support for every expansion immediately,
- flashy presentation over correctness,
- or AI before the rules engine is trustworthy.

A bot that plays a wrong game is not useful.
A simulator with broken timing rules is not useful.
A statistics pipeline on top of inaccurate rules is not useful.

So the order matters:
**engine first, confidence second, scale third.**

---

## Contributor mindset

When contributing, prefer changes that improve one or more of the following:

- correctness,
- clarity,
- testability,
- determinism,
- observability,
- extensibility.

Be careful about changes that:
- hardcode behavior into the CLI,
- bypass legality checks,
- couple UI to engine internals,
- or solve one card in a way that makes future cards harder to model.

A good contribution is not just "it works once."
A good contribution makes the engine easier to trust and easier to grow.

---

## The practical question behind the project

This repo exists because "this card feels broken" is easy to say and hard to prove.

The project's real ambition is to make statements like these testable:

- "Card X increases win rate significantly."
- "Card Y produces unfair tempo swings compared to similar cards."
- "This opening configuration creates a measurable advantage."
- "This strategy dominates under realistic play."

To get there, we first need a game engine that developers can inspect, trust, and extend.

That is the current mission of the project.

## Fixed Demo Pack diagnostics

Run `python -m foursouls.diagnostics --output diagnostic-report` from the repository root (after installing the project). The fixed panel uses the `mixed-edition-demo` profile at 0¢, seeds 0–19, P1/P2, the unchanged combat bot, conservation enabled and a 4,000-command cap per game. Each seed is run twice; ordered actor/command/event records and final state summaries must match. JSON evidence includes the revision, profile ID, starting cents, exact deck distribution/order, policy, results, cap evidence, trace hashes and replayable command prefixes for caps/errors/divergences. Use `--seed N` for a single reproducer or `--cap N` for a shorter investigation. This is a correctness panel, not a research simulator or throughput benchmark. Cap classifications are evidence for review, not automatic proof of correctness. CI uploads the report for Python 3.12.
