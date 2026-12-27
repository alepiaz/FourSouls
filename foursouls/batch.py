"""Run many headless games and add up reproducible results.

A batch is a configuration and a range of game indexes. Each game depends only on
the configuration and its own index, so shards can run in any order or on several
machines, and ``merge`` then gives the files that one single batch would give.

A batch directory holds ``games.jsonl``, one line for each game in index order,
and ``batch.json``, written last: a directory without it is an unfinished batch.

A batch works in summary mode: it digests the commands and events of a game while
it is played and drops them, so memory does not grow with the number of games.
Only a game chosen with ``traces`` keeps its whole trace, until it is saved.
"""

from __future__ import annotations

import argparse
import json
import platform
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass
from hashlib import file_digest, sha256
from itertools import chain
from pathlib import Path
from time import perf_counter

from agents.registry import POLICIES, Policy
from foursouls.diagnostics import (
    CAP,
    DEFAULT_PROFILE,
    NO_WATCHER,
    Run,
    Watcher,
    _digest,
    _json,
    _revision,
    run_seed,
)
from foursouls.engine.rng import RNG
from foursouls.exposure import VERSION as EXPOSURE_VERSION
from foursouls.exposure import Exposure, add_up
from foursouls.performance import performance
from foursouls.profiles import PROFILES, get_profile
from foursouls.scenario import as_scenario

VERSION = 1
SEED_DERIVATION = "sha256-v1"
GAMES = "games.jsonl"
MANIFEST = "batch.json"
PERFORMANCE = "performance.json"  # beside the batch: it differs in every run
EXPOSURE = "exposure.json"  # beside the batch: the counts of each card, on request


@dataclass(frozen=True, slots=True)
class BatchConfig:
    """Everything that decides the result of a game, except its index."""

    master_seed: int
    policies: tuple[str, ...]  # names from the registry, in seat order
    profile_id: str = DEFAULT_PROFILE
    cap: int = CAP  # commands in one game, which then counts as a cap

    def __post_init__(self) -> None:
        seats = get_profile(self.profile_id).seats
        if len(self.policies) != len(seats):
            raise ValueError(f"{self.profile_id} needs one policy for each of {seats}")
        unknown = sorted(set(self.policies) - POLICIES.keys())
        if unknown:
            raise ValueError(f"unknown policies: {unknown}")
        # The bound that scenario replay accepts, so every trace can be replayed.
        if not 1 <= self.cap <= CAP:
            raise ValueError(f"cap must be between 1 and {CAP}")

    def describe(self) -> dict:
        """Record what is needed to run the same games again."""
        profile = get_profile(self.profile_id)
        decks = {
            kind: [asdict(ref) for ref in profile.deck(kind)]
            for kind in ("loot", "treasure", "monster")
        }
        described = {
            "version": VERSION,
            "revision": _revision(),
            "python": platform.python_version(),
            "profile": asdict(profile),
            "deck_sha256": _digest(decks),
            "policies": dict(zip(profile.seats, self.policies, strict=True)),
            "master_seed": self.master_seed,
            "seed_derivation": SEED_DERIVATION,
            "cap": self.cap,
            "conservation": True,
        }
        # Same types as a manifest read back from disk, so the two compare equal.
        return json.loads(_json(described))


def derive_seed(master_seed: int, index: int, stream: str) -> int:
    """Derive one RNG seed of one game, whatever ran before it.

    ``stream`` is ``referee`` or ``policy-N``, where N is a position in seat order.
    Changing this function changes every batch, so it needs a new SEED_DERIVATION.
    """
    key = f"{master_seed}/{index}/{stream}"
    return int.from_bytes(sha256(key.encode()).digest()[:8], "big")


def play(
    config: BatchConfig,
    index: int,
    *,
    keep_trace: bool = True,
    watcher: Watcher = NO_WATCHER,
) -> Run:
    """Play one game of the batch."""
    policies: dict[str, Policy] = {}
    seats = get_profile(config.profile_id).seats
    for position, (seat, name) in enumerate(zip(seats, config.policies, strict=True)):
        seed = derive_seed(config.master_seed, index, f"policy-{position}")
        policies[seat] = POLICIES[name](RNG(seed=seed))
    seed = derive_seed(config.master_seed, index, "referee")
    return run_seed(
        seed,
        config.cap,
        config.profile_id,
        policies,
        keep_trace=keep_trace,
        watcher=watcher,
    )


def _row(index: int, summary: dict) -> dict:
    """Keep the result of a game, with its digests in place of the final state."""
    final = summary["final"]
    kept = {key: val for key, val in summary.items() if key not in ("cap", "final")}
    return {"index": index, "turns": final["turn"] if final else None, **kept}


def _save(
    output: Path, config: dict, start: int, games: int, rows: Iterable[dict]
) -> dict:
    """Write each game as it arrives, then the manifest with the totals."""
    outcomes, winners, commands = Counter(), Counter(), Counter()
    digest = sha256()
    output.mkdir(parents=True, exist_ok=True)
    with (output / GAMES).open("xb") as lines:
        for index, row in enumerate(rows, start):
            if row["index"] != index:
                raise ValueError(f"expected game {index}, got {row['index']}")
            line = (_json(row) + "\n").encode()
            lines.write(line)
            digest.update(line)
            outcomes[row["outcome"]] += 1
            if row["outcome"] == "win":  # a won game can still end in an error
                winners[row["winner"]] += 1
            commands.update(row["command_counts"])
    totals = {
        "attempts": games,
        "wins": outcomes["win"],
        "ties": outcomes["tie"],
        "caps": outcomes["cap"],
        "errors": outcomes["error"],
        "wins_by_seat": {seat: winners[seat] for seat in config["policies"]},
        "commands": commands.total(),
        "command_counts": dict(commands),
    }
    if sum(totals[key] for key in ("wins", "ties", "caps", "errors")) != games:
        raise ValueError(f"{dict(outcomes)} do not add up to {games} games")
    manifest = {
        "config": config,
        "start": start,
        "games": games,
        "games_sha256": digest.hexdigest(),
        "totals": totals,
    }
    (output / MANIFEST).write_bytes((_json(manifest) + "\n").encode())
    return manifest


def _save_exposure(output: Path, manifest: dict, cards: dict[str, dict]) -> None:
    """Write the counts of each card, with the digest of the games they belong to."""
    record = {
        "version": EXPOSURE_VERSION,
        **{key: manifest[key] for key in ("start", "games", "games_sha256")},
        "cards": cards,
    }
    (output / EXPOSURE).write_bytes((_json(record) + "\n").encode())


def _play_row(
    config: BatchConfig, index: int, output: Path, *, traced: bool, watcher: Watcher
) -> dict:
    """Play one game and return its row, releasing the run before the next game."""
    run = play(config, index, keep_trace=traced, watcher=watcher)
    if traced:
        scenario = _json(as_scenario(run, config.profile_id)) + "\n"
        (output / f"game-{index}.json").write_bytes(scenario.encode())
    return _row(index, run.summary)


def run_batch(
    config: BatchConfig,
    games: int,
    output: Path,
    *,
    start: int = 0,
    traces: Collection[int] = (),
    exposure: bool = False,
) -> dict:
    """Play games ``start`` to ``start + games - 1`` and return the manifest.

    ``traces`` names the games to save as scenarios too, and ``exposure`` counts how
    often each card is offered, obtained and used. Both are evidence beside the
    batch, so they change neither its files nor its digest.
    """
    if start < 0 or games < 1:
        raise ValueError("a batch needs at least one game and a start from 0")
    indexes = range(start, start + games)
    outside = sorted(game for game in traces if game not in indexes)
    if outside:
        raise ValueError(f"traced games are not in this batch: {outside}")
    recorder = Exposure(get_profile(config.profile_id)) if exposure else None
    rows = (
        _play_row(
            config,
            index,
            output,
            traced=index in traces,
            watcher=recorder or NO_WATCHER,
        )
        for index in indexes
    )
    manifest = _save(output, config.describe(), start, games, rows)
    if recorder is not None:
        _save_exposure(output, manifest, recorder.cards())
    return manifest


def _read_manifest(shard: Path) -> dict:
    manifest = json.loads((shard / MANIFEST).read_text(encoding="utf-8"))
    if manifest["config"]["version"] != VERSION:
        raise ValueError(f"{shard}: unsupported batch version")
    with (shard / GAMES).open("rb") as lines:
        if file_digest(lines, "sha256").hexdigest() != manifest["games_sha256"]:
            raise ValueError(f"{shard}: games do not match their recorded digest")
    return manifest


def _read_games(shard: Path) -> Iterator[dict]:
    with (shard / GAMES).open(encoding="utf-8") as lines:
        yield from map(json.loads, lines)


def _read_exposure(shard: Path, manifest: dict) -> dict[str, dict]:
    """Read the counts of a shard, which must be of the games beside them."""
    record = json.loads((shard / EXPOSURE).read_text(encoding="utf-8"))
    if record["version"] != EXPOSURE_VERSION:
        raise ValueError(f"{shard}: unsupported exposure version")
    if record["games_sha256"] != manifest["games_sha256"]:
        raise ValueError(f"{shard}: card counts of other games")
    return record["cards"]


def _merge_exposures(
    shards: Sequence[Path], manifests: Sequence[dict]
) -> dict[str, dict] | None:
    """Add up the counts of every shard, or return None if no shard has them."""
    without = [shard for shard in shards if not (shard / EXPOSURE).exists()]
    if len(without) == len(shards):
        return None
    if without:
        raise ValueError(f"{without[0]}: no {EXPOSURE}, but another shard has it")
    return add_up(map(_read_exposure, shards, manifests))


def merge(shards: Sequence[Path], output: Path) -> dict:
    """Join adjacent shards, given in order, into the batch they are parts of."""
    manifests = [_read_manifest(shard) for shard in shards]
    config, start = manifests[0]["config"], manifests[0]["start"]
    if config["revision"] == "unavailable":
        raise ValueError("shards of an unknown revision may come from different code")
    games = 0
    for shard, manifest in zip(shards, manifests, strict=True):
        if manifest["config"] != config:
            raise ValueError(f"{shard}: different configuration from {shards[0]}")
        if manifest["start"] != start + games:
            raise ValueError(
                f"{shard}: starts at game {manifest['start']}, expected {start + games}"
            )
        games += manifest["games"]
    cards = _merge_exposures(shards, manifests)
    rows = chain.from_iterable(map(_read_games, shards))
    manifest = _save(output, config, start, games, rows)
    if cards is not None:
        _save_exposure(output, manifest, cards)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run many headless games, or merge the shards of one batch."
    )
    actions = parser.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="play a range of games")
    run.add_argument("output", type=Path)
    run.add_argument("--games", type=int, required=True)
    run.add_argument("--start", type=int, default=0, help="index of the first game")
    run.add_argument("--master-seed", type=int, default=0)
    run.add_argument(
        "--policies",
        nargs="+",
        choices=POLICIES,
        help="one for each seat, in seat order (default: combat for all)",
    )
    run.add_argument("--profile", choices=PROFILES, default=DEFAULT_PROFILE)
    run.add_argument("--cap", type=int, default=CAP)
    run.add_argument(
        "--trace",
        type=int,
        action="append",
        default=[],
        help="also save this game for foursouls.scenario replay; repeat for more",
    )
    run.add_argument(
        "--measure",
        action="store_true",
        help=f"also write {PERFORMANCE}: speed, peak memory, machine and log settings",
    )
    run.add_argument(
        "--exposure",
        action="store_true",
        help=f"also write {EXPOSURE}: how often each card is offered, obtained, used",
    )
    join = actions.add_parser("merge", help="join adjacent shards, given in order")
    join.add_argument("output", type=Path)
    join.add_argument("shards", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        if args.action == "merge":
            manifest = merge(args.shards, args.output)
        else:
            seats = get_profile(args.profile).seats
            policies = tuple(args.policies or ["combat"] * len(seats))
            config = BatchConfig(args.master_seed, policies, args.profile, args.cap)
            started = perf_counter()
            manifest = run_batch(
                config,
                args.games,
                args.output,
                start=args.start,
                traces=args.trace,
                exposure=args.exposure,
            )
            if args.measure:
                record = performance(manifest, perf_counter() - started, args.trace)
                line = _json(record) + "\n"
                (args.output / PERFORMANCE).write_bytes(line.encode())
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"{error}\n")
    print(_json({key: manifest[key] for key in ("games_sha256", "totals")}))
    return int(manifest["totals"]["errors"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
