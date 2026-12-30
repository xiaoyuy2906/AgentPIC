"""Search the shape of a planar device for the lowest loss, with a 3D simulation per candidate.

    uv run --group em python -m agentpic.optimize_shape goals/<goal>.json [--write FILE | --rescore FILE]

The device is data: strips whose widths and positions name parameters. The TypeScript core
resolves and checks every candidate, KLayout fills gaps too narrow to make and checks the drawn
shape; what either rejects is recorded and never simulated. The strategy that suits the number of
simulations (`strategies.suited`) proposes the next one. The start and the winner are solved again on a finer grid, and
only that comparison says whether the search improved anything. Scoring is in `evaluate_shape`;
--rescore scores a stored winner and its start again after the scorer has changed.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from agentpic.evaluate_shape import FINAL_LAYERS, SEARCH_LAYERS, Simulator, drawn, fingerprint
from agentpic.extras import require
from agentpic.optimize_line import core
from agentpic.strategies import suited

REJECTED_FACTOR = 1.5


def search(
    goal: dict, check, simulate, report=lambda row: None, strategy=None, seed: int = 0
) -> tuple[dict, list[dict]]:
    """Run a strategy from the goal's start until it stops or the simulations are spent.

    `check` judges one candidate and `simulate` scores it. The start is always scored first.
    """
    strategy = strategy or suited(goal["max_evaluations"])
    names = list(goal["parameters"])
    journal: list[dict] = []
    seen: dict[tuple, float] = {}

    class Spent(Exception):
        pass

    def score(vector) -> float:
        values = {k: round(float(v), 4) for k, v in zip(names, vector, strict=True)}
        key = tuple(values.values())
        if key in seen:
            return seen[key]
        checked = check(values)
        if checked["problems"]:
            row = {**values, "rejected": checked["problems"]}
            # Worse than anything simulated, yet close enough to keep the model usable.
            seen[key] = REJECTED_FACTOR * max(j["loss_db"] for j in journal if "loss_db" in j)
        else:
            if sum("loss_db" in j for j in journal) >= goal["max_evaluations"]:
                raise Spent
            row = {**values, **simulate(checked["shape"])}
            seen[key] = row["loss_db"]
        journal.append(row)
        report(row)
        return seen[key]

    low, high = (np.array([goal["parameters"][k][i] for k in names]) for i in (0, 1))
    start = np.array([goal["start"][k] for k in names])

    def scaled(u) -> float:
        return score(low + np.clip(u, 0, 1) * (high - low))

    origin = (start - low) / (high - low)
    try:
        scaled(origin)
        strategy(scaled, origin, np.random.default_rng(seed))
    except Spent:
        pass
    best = min((j for j in journal if "loss_db" in j), key=lambda j: j["loss_db"])
    return {k: best[k] for k in names}, journal


def checker(goal: dict, goal_file: Path):
    def check(values: dict) -> dict:
        checked = core("shape-candidates", goal_file, json.dumps([values]))[0]
        if checked["problems"]:
            return checked
        shape, problems = drawn(goal, checked["strips"])
        return {"problems": problems, "shape": shape}

    return check


def optimize(goal_file: Path, log=print) -> dict:
    goal = core("shape-goal", goal_file)
    check = checker(goal, goal_file)

    best, journal = search(
        goal, check, Simulator(goal, SEARCH_LAYERS), lambda row: log(json.dumps(row), flush=True)
    )
    return judge(goal, check, best) | {"journal": journal}


def judge(goal: dict, check, best: dict) -> dict:
    """The winner next to its start, on the finer grid."""
    final = Simulator(goal, FINAL_LAYERS)
    start = final(check(dict(goal["start"]))["shape"])
    shape = check(best)["shape"]
    winner = final(shape)
    return {
        "goal": goal["name"],
        "evaluator": fingerprint(goal),
        "parameters": best,
        "start": start,
        "winner": winner,
        "layers": {"search": SEARCH_LAYERS, "final": FINAL_LAYERS},
        "outline_um": shape,
    }


def rescore(goal_file: Path, stored: Path) -> dict:
    goal, old = core("shape-goal", goal_file), json.loads(stored.read_text())
    new = judge(goal, checker(goal, goal_file), old["parameters"])
    # The journal keeps the scores the search saw.
    return new | {"journal": old["journal"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("goal", type=Path)
    parser.add_argument("--write", type=Path, help="JSON file for the result and its journal")
    parser.add_argument("--rescore", type=Path, help="stored result to score again, in place")
    args = parser.parse_args()
    require("fdtdx")
    result = rescore(args.goal, args.rescore) if args.rescore else optimize(args.goal)
    args.write = args.write or args.rescore
    # The core checks the whole search again and alone decides whether it met the goal.
    result |= core("shape-result", args.goal, json.dumps(result))
    if args.write:
        args.write.write_text(json.dumps(result, indent=1) + "\n")
    print(
        json.dumps(
            {k: v for k, v in result.items() if k not in ("journal", "outline_um")}, indent=1
        )
    )
    if not result["meets_goal"]:
        raise SystemExit("The best shape does not meet the goal")


if __name__ == "__main__":
    main()
