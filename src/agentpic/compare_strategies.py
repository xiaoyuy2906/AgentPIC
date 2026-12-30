"""Compare search strategies on the same tasks with the same number of simulations.

    uv run --group em python -m agentpic.compare_strategies FILE [--only NAME ...]
        [--simulations N] [--seeds N ...]

Tasks are ordinary shape goals, simulated on a grid too coarse for a real loss but coarse for
every strategy alike. Every strategy runs from the same few starts: the goal's own and others up to
0.02 of each range away, because one start says little about the next. Every scored shape goes to
FILE's neighbour `*.journal.jsonl`, for whoever writes the next strategy. Only strategies that win
on `goals/practice` meet `goals/held-out`. This module runs the trials; the TypeScript core parses
them and decides (`strategy-verdict.ts`).

An idea found in one round's journals needs new seeds in the next, or it is tested on its own source.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from agentpic.evaluate_shape import Simulator, fingerprint
from agentpic.extras import require
from agentpic.optimize_line import core
from agentpic.optimize_shape import checker, search
from agentpic.strategies import STRATEGIES

LAYERS = 4  # even, because the core is halved by symmetry
SEEDS = (0, 1, 2, 3)
MOVED = 0.02  # of each parameter's range
BASELINE = "cobyqa"
ROOT = Path(__file__).resolve().parents[2]


def started(goal: dict, check, seed: int) -> dict:
    """The goal from the start that belongs to a seed; seed 0 is the goal's own."""
    rng = np.random.default_rng(seed)
    start = dict(goal["start"])
    while seed:
        for k, (low, high) in goal["parameters"].items():
            moved = goal["start"][k] + rng.uniform(-MOVED, MOVED) * (high - low)
            start[k] = round(float(np.clip(moved, low, high)), 4)
        if not check(start)["problems"]:
            break
    return {**goal, "start": start}


def trial(job: tuple[str, str, int, int | None]) -> tuple[dict, list[dict]]:
    goal_file, name, seed, simulations = Path(job[0]), *job[1:]
    goal = core("shape-goal", goal_file)
    goal["max_evaluations"] = simulations or goal["max_evaluations"]
    check = checker(goal, goal_file)
    _, journal = search(
        started(goal, check, seed),
        check,
        Simulator(goal, LAYERS),
        strategy=STRATEGIES[name],
        seed=seed,
    )
    scores = [row["loss_db"] for row in journal if "loss_db" in row]
    result = {
        "task": goal["name"],
        "strategy": name,
        "seed": seed,
        "evaluator": fingerprint(goal),
        "start_db": scores[0],
        "best_db": min(scores),
        "simulations": len(scores),
        "rejected": len(journal) - len(scores),
    }
    return result, journal


def compete(
    folder: Path,
    names: list[str],
    workers: int,
    log: Path,
    seeds: Sequence[int] = SEEDS,
    simulations: int | None = None,
) -> list[dict]:
    files = sorted(folder.glob("*.json"))
    jobs = [(str(f), n, s, simulations) for s in seeds for f in files for n in names]
    trials: list[dict] = []
    with ProcessPoolExecutor(workers) as pool:
        for (_, name, seed, _), (result, journal) in zip(jobs, pool.map(trial, jobs), strict=True):
            with log.open("a") as file:
                for row in journal:
                    where = {"task": result["task"], "strategy": name, "seed": seed}
                    file.write(json.dumps({**where, **row}) + "\n")
            trials.append(result)
            print(json.dumps(result), flush=True)
    return trials


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("round", type=Path, help="JSON file for the trials")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--only", nargs="+", choices=sorted(set(STRATEGIES) - {BASELINE}))
    parser.add_argument("--simulations", type=int, help="per search, instead of each goal's own")
    parser.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    args = parser.parse_args()
    require("fdtdx")
    names = [BASELINE, *(args.only or [n for n in STRATEGIES if n != BASELINE])]
    log = args.round.with_suffix(".journal.jsonl")
    log.write_text("")
    code = (Path(__file__).parent / "strategies.py").read_bytes()
    goals = sorted((ROOT / "goals/practice").glob("*.json"))
    record = {
        "baseline": BASELINE,
        "strategies_sha256": hashlib.sha256(code).hexdigest(),
        "layers": LAYERS,
        "max_simulations": args.simulations
        or max(core("shape-goal", g)["max_evaluations"] for g in goals),
        "practice": compete(
            ROOT / "goals/practice", names, args.workers, log, args.seeds, args.simulations
        ),
        "held_out": [],
    }

    def verdicts() -> list[dict]:
        args.round.write_text(json.dumps(record, indent=1) + "\n")
        return core("strategy-verdict", args.round)

    winners = [v["strategy"] for v in verdicts() if v["decision"] == "needs_held_out"]
    if winners:
        record["held_out"] = compete(
            ROOT / "goals/held-out",
            [BASELINE, *winners],
            args.workers,
            log,
            args.seeds,
            args.simulations,
        )
    print(json.dumps(verdicts(), indent=1))


if __name__ == "__main__":
    main()
