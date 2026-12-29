"""Compare search strategies on the same tasks with the same number of simulations.

    uv run --group em python -m agentpic.compare_strategies FILE

Tasks are ordinary shape goals, simulated on a grid too coarse for a real loss but coarse for
every strategy alike. Only strategies that win on `goals/practice` meet `goals/held-out`. This
module runs the trials; the TypeScript core parses them and decides (`strategy-verdict.ts`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from agentpic.evaluate_shape import Simulator, fingerprint
from agentpic.optimize_line import core
from agentpic.optimize_shape import checker, search
from agentpic.strategies import STRATEGIES

LAYERS = 4  # even, because the core is halved by symmetry
SEEDS = (0, 1)
BASELINE = "cobyqa"
ROOT = Path(__file__).resolve().parents[2]


def trial(job: tuple[str, str, int]) -> dict:
    goal_file, name, seed = Path(job[0]), job[1], job[2]
    goal = core("shape-goal", goal_file)
    _, journal = search(
        goal,
        checker(goal, goal_file),
        Simulator(goal, LAYERS),
        strategy=STRATEGIES[name],
        seed=seed,
    )
    scores = [row["loss_db"] for row in journal if "loss_db" in row]
    return {
        "task": goal["name"],
        "strategy": name,
        "seed": seed,
        "evaluator": fingerprint(goal),
        "start_db": scores[0],
        "best_db": min(scores),
        "simulations": len(scores),
        "rejected": len(journal) - len(scores),
    }


def compete(folder: Path, names: list[str], workers: int) -> list[dict]:
    jobs = [(str(f), n, s) for f in sorted(folder.glob("*.json")) for n in names for s in SEEDS]
    trials = []
    with ProcessPoolExecutor(workers) as pool:
        for result in pool.map(trial, jobs):
            trials.append(result)
            print(json.dumps(result), flush=True)
    return trials


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("round", type=Path, help="JSON file for the trials")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    code = (Path(__file__).parent / "strategies.py").read_bytes()
    goals = sorted((ROOT / "goals/practice").glob("*.json"))
    record = {
        "baseline": BASELINE,
        "strategies_sha256": hashlib.sha256(code).hexdigest(),
        "layers": LAYERS,
        "max_simulations": max(core("shape-goal", g)["max_evaluations"] for g in goals),
        "practice": compete(ROOT / "goals/practice", list(STRATEGIES), args.workers),
        "held_out": [],
    }

    def verdicts() -> list[dict]:
        args.round.write_text(json.dumps(record, indent=1) + "\n")
        return core("strategy-verdict", args.round)

    winners = [v["strategy"] for v in verdicts() if v["decision"] == "needs_held_out"]
    if winners:
        record["held_out"] = compete(ROOT / "goals/held-out", [BASELINE, *winners], args.workers)
    print(json.dumps(verdicts(), indent=1))


if __name__ == "__main__":
    main()
