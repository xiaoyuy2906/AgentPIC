"""Compare search strategies on the same tasks with the same number of simulations.

    uv run --group em python -m agentpic.compare_strategies FILE [--only NAME ...]

Tasks are ordinary shape goals, simulated on a grid too coarse for a real loss but coarse for
every strategy alike. A strategy that draws no random numbers gives the same result for every
seed, so it is simulated once. Every scored shape goes to FILE's neighbour `*.journal.jsonl`, for
whoever writes the next strategy. Only strategies that win on `goals/practice` meet `goals/held-out`. This
module runs the trials; the TypeScript core parses them and decides (`strategy-verdict.ts`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from agentpic.evaluate_shape import Simulator, fingerprint
from agentpic.extras import require
from agentpic.optimize_line import core
from agentpic.optimize_shape import checker, search
from agentpic.strategies import STRATEGIES

LAYERS = 4  # even, because the core is halved by symmetry
SEEDS = (0, 1)
BASELINE = "cobyqa"
ROOT = Path(__file__).resolve().parents[2]


def trial(job: tuple[str, str, int]) -> tuple[dict, list[dict], bool]:
    goal_file, name, seed = Path(job[0]), job[1], job[2]
    goal = core("shape-goal", goal_file)
    drew = False

    def strategy(score, start, rng) -> None:
        nonlocal drew
        before = rng.bit_generator.state
        try:
            STRATEGIES[name](score, start, rng)
        finally:
            drew = rng.bit_generator.state != before

    _, journal = search(
        goal,
        checker(goal, goal_file),
        Simulator(goal, LAYERS),
        strategy=strategy,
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
    return result, journal, drew


def compete(folder: Path, names: list[str], workers: int, log: Path) -> list[dict]:
    pairs = [(str(f), n) for f in sorted(folder.glob("*.json")) for n in names]
    trials: list[dict] = []
    drawing: list[tuple[str, str]] = []

    def keep(jobs, results) -> None:
        for (goal_file, name, seed), (result, journal, drew) in zip(jobs, results, strict=True):
            with log.open("a") as file:
                for row in journal:
                    where = {"task": result["task"], "strategy": name, "seed": seed}
                    file.write(json.dumps({**where, **row}) + "\n")
            seeds = [seed]
            if seed == SEEDS[0]:
                if drew:
                    drawing.append((goal_file, name))
                else:
                    seeds = list(SEEDS)
            for s in seeds:
                trials.append({**result, "seed": s})
            print(json.dumps(result), flush=True)

    with ProcessPoolExecutor(workers) as pool:
        first = [(*p, SEEDS[0]) for p in pairs]
        keep(first, pool.map(trial, first))
        rest = [(*p, s) for p in drawing for s in SEEDS[1:]]
        keep(rest, pool.map(trial, rest))
    return trials


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("round", type=Path, help="JSON file for the trials")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--only", nargs="+", choices=sorted(set(STRATEGIES) - {BASELINE}))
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
        "max_simulations": max(core("shape-goal", g)["max_evaluations"] for g in goals),
        "practice": compete(ROOT / "goals/practice", names, args.workers, log),
        "held_out": [],
    }

    def verdicts() -> list[dict]:
        args.round.write_text(json.dumps(record, indent=1) + "\n")
        return core("strategy-verdict", args.round)

    winners = [v["strategy"] for v in verdicts() if v["decision"] == "needs_held_out"]
    if winners:
        record["held_out"] = compete(
            ROOT / "goals/held-out", [BASELINE, *winners], args.workers, log
        )
    print(json.dumps(verdicts(), indent=1))


if __name__ == "__main__":
    main()
