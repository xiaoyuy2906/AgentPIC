"""Search the shape of a planar device for the lowest loss, with a 3D simulation per candidate.

    uv run --group em python -m agentpic.optimize_shape goals/<goal>.json [--write FILE]

The device is data: strips whose widths and positions name parameters. The TypeScript core
resolves and checks every candidate; what it rejects is recorded and never simulated. SciPy's
Nelder-Mead proposes the next one. The start and the winner are solved again on a finer grid, and
only that comparison says whether the search improved anything.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

from agentpic.optimize_line import core

SEARCH_LAYERS = 6
FINAL_LAYERS = 8
REJECTED_DB = 100.0
FIRST_STEP = 0.05  # of each parameter's range


def outline(strip: dict, spacing_um: float = 0.02) -> list[tuple[float, float]]:
    """Polygon of a strip; monotone cubic edges stay between the values at the stations."""
    from scipy.interpolate import PchipInterpolator

    at, centre, width = (
        np.array([s[k] for s in strip["stations"]]) for k in ("at_um", "centre_um", "width_um")
    )
    if strip["mirrored"]:
        at = np.concatenate([-at[:0:-1], at])
        centre, width = (np.concatenate([v[:0:-1], v]) for v in (centre, width))
    s = np.linspace(at[0], at[-1], math.ceil((at[-1] - at[0]) / spacing_um) + 1)
    middle, half = PchipInterpolator(at, centre)(s), PchipInterpolator(at, width)(s) / 2
    along = [*zip(s, middle - half, strict=True)]
    points = along + [*zip(s[::-1], (middle + half)[::-1], strict=True)]
    return [(b, a) if strip["axis"] == "y" else (a, b) for a, b in points]


def guide(port, region_um, far_um: float = 100.0) -> list[tuple[float, float]]:
    """Straight guide from the edge of the region outwards."""
    low, high = port["centre_um"] - port["width_um"] / 2, port["centre_um"] + port["width_um"] / 2
    along_x = port["side"] in ("west", "east")
    sign = 1 if port["side"] in ("east", "north") else -1
    near, far = sign * region_um[0 if along_x else 1] / 2, sign * far_um
    corners = [(near, low), (far, low), (far, high), (near, high)]
    return corners if along_x else [(b, a) for a, b in corners]


class Simulator:
    """Mean loss of resolved strips; the reference guide is solved once per grid."""

    def __init__(self, goal: dict, layers: int):
        self.goal, self.layers, self.reference = goal, layers, None

    def field(self, outlines: list) -> np.ndarray:
        from agentpic.backends.planar_fdtd import output_field

        goal = self.goal
        return output_field(
            outlines,
            **goal["stack"],
            input_width_um=goal["input"]["width_um"],
            region_um=tuple(goal["region_um"]),
            wavelengths_um=goal["wavelengths_um"],
            layers=self.layers,
            mirror_y=goal["mirror_y"],
        )["field"]

    def __call__(self, strips: list[dict]) -> dict:
        from agentpic.backends.planar_fdtd import mode_transmission

        goal = self.goal
        if self.reference is None:
            low, high = -goal["input"]["width_um"] / 2, goal["input"]["width_um"] / 2
            self.reference = self.field([[(-100, low), (100, low), (100, high), (-100, high)]])
        ports = [guide(p, goal["region_um"]) for p in (goal["input"], *goal["outputs"])]
        found = mode_transmission(self.field([outline(s) for s in strips] + ports), self.reference)
        return {
            "loss_db": float(-10 * np.log10(np.mean(found))),
            "transmission": np.round(found, 5).tolist(),
        }


def search(goal: dict, check, simulate, report=lambda row: None) -> tuple[dict, list[dict]]:
    """Nelder-Mead from the goal's start. `check` judges one candidate, `simulate` scores it."""
    from scipy.optimize import minimize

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
            seen[key] = REJECTED_DB
        else:
            if sum("loss_db" in j for j in journal) >= goal["max_evaluations"]:
                raise Spent
            row = {**values, **simulate(checked["strips"])}
            seen[key] = row["loss_db"]
        journal.append(row)
        report(row)
        return seen[key]

    start = np.array([goal["start"][k] for k in names])
    span = np.array([goal["parameters"][k][1] - goal["parameters"][k][0] for k in names])
    high = np.array([goal["parameters"][k][1] for k in names])
    step = np.where(start + FIRST_STEP * span > high, -1, 1) * FIRST_STEP * span
    simplex = np.vstack([start, start + np.diag(step)])
    try:
        minimize(
            score,
            start,
            method="Nelder-Mead",
            options={"initial_simplex": simplex, "xatol": 2e-3, "fatol": 2e-4, "maxiter": 10**4},
        )
    except Spent:
        pass
    best = min((j for j in journal if "loss_db" in j), key=lambda j: j["loss_db"])
    return {k: best[k] for k in names}, journal


def optimize(goal_file: Path, log=print) -> dict:
    goal = core("shape-goal", goal_file)

    def check(values: dict) -> dict:
        return core("shape-candidates", goal_file, json.dumps([values]))[0]

    best, journal = search(
        goal, check, Simulator(goal, SEARCH_LAYERS), lambda row: log(json.dumps(row), flush=True)
    )
    final = Simulator(goal, FINAL_LAYERS)
    start = final(check(dict(goal["start"]))["strips"])
    winner = final(check(best)["strips"])
    return {
        "goal": goal["name"],
        "parameters": best,
        "start": start,
        "winner": winner,
        "meets_goal": winner["loss_db"] <= goal["maximum_loss_db"],
        "improved": winner["loss_db"] < start["loss_db"],
        "layers": {"search": SEARCH_LAYERS, "final": FINAL_LAYERS},
        "journal": journal,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("goal", type=Path)
    parser.add_argument("--write", type=Path, help="JSON file for the result and its journal")
    args = parser.parse_args()
    result = optimize(args.goal)
    if args.write:
        args.write.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "journal"}, indent=1))
    if not result["meets_goal"]:
        raise SystemExit("The best shape does not meet the goal")


if __name__ == "__main__":
    main()
