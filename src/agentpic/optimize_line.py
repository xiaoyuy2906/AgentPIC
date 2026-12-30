"""Search the electrodes of a push-pull line for the lowest voltage that meets a goal.

    uv run --group em python -m agentpic.optimize_line goals/<goal>.json [--write FILE]

Each round proposes a small grid of signal widths and gaps around the best one so far and halves
its step when nothing improves. The TypeScript core parses and compiles every candidate; what it
rejects is recorded and never simulated. The length follows from the goal: the longest line that
still meets bandwidth and loss. The winner is solved again with its drawn pads and tapers.
A result is a proposal: it enters a PDK only through `characterize_modulator` and its criteria.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from agentpic.characterize_modulator import evaluate
from agentpic.electro_optic import conductor_loss_np_per_m
from agentpic.extras import require
from agentpic.frequency_response import (
    LINE_KEYS,
    SLICES,
    STATIONS,
    DrawnLine,
    dc_resistance_ohm_per_m,
    solve_taper,
)
from agentpic.ir import EngineeringIR, LineGoal
from agentpic.push_pull import PushPullLine

ROOT = Path(__file__).resolve().parents[2]
WORKERS = 6
FIRST_GRID = 4
SMALLEST_STEP_UM = {"signal_width_um": 0.5, "gap_um": 0.1}
LENGTH_STEP_UM = 50.0
SEARCH = {"optical_grid_um": 0.035, "static_grid_um": 0.04}
FINAL = {"optical_grid_um": 0.025, "static_grid_um": 0.02}


def core(command: str, goal: Path, stdin: str | None = None):
    """The TypeScript core's answer; it is the only judge of what may be simulated."""
    done = subprocess.run(
        ["node", "--import", "tsx", "core/src/cli.ts", command, str(goal.resolve())],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        text=True,
    )
    if done.returncode:
        raise ValueError(done.stderr.strip())
    return json.loads(done.stdout)


def solve(job: tuple) -> dict:
    """Line constants, phase per volt and light absorbed by the metal of one cross-section."""
    pdk, line, settings = job
    result = evaluate((pdk, line, settings))
    resistivity = pdk["materials"][line["material"]]["resistivity_ohm_m"]["value"]
    loss = conductor_loss_np_per_m(
        result["vacuum_capacitance_f_per_m"],
        result["recessed_vacuum_capacitance_f_per_m"],
        result["recess_um"],
        result["impedance_ohm"],
        resistivity,
        1.0,
    )
    kept = (*LINE_KEYS[:3], "metal_loss_db_per_cm")
    return {k: result[k] for k in kept} | {
        "root_hertz_loss": loss,
        "dc_resistance_ohm_per_m": dc_resistance_ohm_per_m(line, resistivity),
    }


class UniformLine(DrawnLine):
    """The modulated length alone, between the goal's source and load."""

    def __init__(self, solved: dict, group_index: float):
        self.values = {k: np.array([solved[k]]) for k in LINE_KEYS}
        self.group_index = np.array([group_index])
        self.lengths = np.zeros(1)
        self.uniform = 0


def longest(drawn: DrawnLine, goal: LineGoal, loss_db_per_cm: float) -> float | None:
    """Longest line within bandwidth, reflection and loss, on the length grid, or None."""
    low, high = goal.length_um
    high = min(high, goal.maximum_line_loss_db / loss_db_per_cm * 1e4)
    lengths = np.arange(math.ceil(low / LENGTH_STEP_UM), int(high / LENGTH_STEP_UM + 1e-9) + 1)
    # Fine enough for the ripple between the line's ends.
    frequencies = np.append(
        np.arange(1, goal.minimum_bandwidth_ghz, 1.5), goal.minimum_bandwidth_ghz
    )
    ends = {"source_ohm": goal.source_ohm, "load_ohm": goal.load_ohm}

    def responses(steps: int) -> tuple[bool, bool]:
        drawn.lengths[drawn.uniform] = steps * LENGTH_STEP_UM * 1e-6
        rows = [drawn.at(float(f) * 1e9, **ends) for f in frequencies]
        return (
            min(r["modulation"] for r in rows) >= 10 ** (-3 / 20),
            max(r["reflection"] for r in rows) <= 10 ** (goal.maximum_reflection_db / 20),
        )

    def meets(steps: int) -> bool:
        return responses(steps)[0]

    # The response falls with length, so the lengths within bandwidth end at one point.
    if not len(lengths) or not meets(lengths[0]):
        return None
    good, bad = 0, len(lengths)
    while bad - good > 1:
        middle = (good + bad) // 2
        good, bad = (middle, bad) if meets(lengths[middle]) else (good, middle)
    # Reflection ripples with length, so step down to the first length that satisfies both.
    while good >= 0 and not all(responses(lengths[good])):
        good -= 4
    return float(lengths[good] * LENGTH_STEP_UM) if good >= 0 else None


def half_wave_voltage(solved: dict, length_um: float) -> float:
    return solved["single_arm_vpi_length_v_cm"] / 2 / (length_um * 1e-4)


def grid(centre: dict, step: dict, goal: LineGoal) -> list[dict]:
    """The 3 × 3 neighbourhood of the best candidate, kept inside the goal's ranges."""

    def around(key: str) -> list[float]:
        low, high = getattr(goal, key)
        return sorted(
            {round(min(max(centre[key] + k * step[key], low), high), 3) for k in (-1, 0, 1)}
        )

    return [
        {"signal_width_um": w, "gap_um": g}
        for w in around("signal_width_um")
        for g in around("gap_um")
    ]


def search(goal: LineGoal, evaluate_all, check_all) -> tuple[dict | None, list[dict]]:
    """Coordinate-free grid descent. `check_all` judges a batch, `evaluate_all` simulates it."""
    keys = tuple(SMALLEST_STEP_UM)
    spans = {k: getattr(goal, k) for k in keys}
    step = {k: (high - low) / (FIRST_GRID - 1) for k, (low, high) in spans.items()}
    axes = [np.round(np.linspace(*spans[k], FIRST_GRID), 3).tolist() for k in keys]
    batch = [dict(zip(keys, (w, g), strict=True)) for w in axes[0] for g in axes[1]]
    seen, journal, best, spent, round_number = set(), [], None, 0, 0
    while batch and spent < goal.max_evaluations:
        new = [c for c in batch if tuple(c.values()) not in seen]
        new = new[: goal.max_evaluations - spent]
        seen |= {tuple(c.values()) for c in new}
        checked = check_all(new) if new else []
        legal = [c["candidate"] for c in checked if not c["problems"]]
        journal += [
            {"round": round_number, **c["candidate"], "rejected": c["problems"]}
            for c in checked
            if c["problems"]
        ]
        results = evaluate_all(legal) if legal else []
        spent += len(legal)
        journal += [{"round": round_number, **r} for r in results]
        found = min(
            (r for r in results if r["vpi_v"] is not None), key=lambda r: r["vpi_v"], default=None
        )
        improved = found is not None and (best is None or found["vpi_v"] < best["vpi_v"])
        if improved:
            best = found
        if best is None:
            break
        if round_number == 0 or not improved:
            if all(step[k] <= SMALLEST_STEP_UM[k] for k in keys):
                break
            step = {k: max(step[k] / 2, SMALLEST_STEP_UM[k]) for k in keys}
        round_number += 1
        batch = grid(best, step, goal)
    return best, journal


def optimize(goal_file: Path) -> dict:
    compiled = core("line-goal", goal_file)
    goal = LineGoal.model_validate(compiled["goal"])
    ir = EngineeringIR.model_validate(compiled["ir"])
    name = compiled["electrodes"]
    pdk = ir.technology.model_dump(mode="json")
    base = pdk["electrodes"][name]
    guide = pdk["cross_sections"][base["cross_section"]]["mode"]

    with ProcessPoolExecutor(WORKERS) as pool:

        def simulate(candidates: list[dict]) -> list[dict]:
            solved = pool.map(solve, [(pdk, base | c, SEARCH) for c in candidates])
            rows = []
            for c, s in zip(candidates, solved, strict=True):
                loss = guide["loss_db_per_cm"] + s["metal_loss_db_per_cm"]
                length = longest(UniformLine(s, guide["group_index"]), goal, loss)
                rows.append(
                    {
                        **c,
                        "length_um": length,
                        "vpi_v": None if length is None else half_wave_voltage(s, length),
                        "line_loss_db": None if length is None else loss * length * 1e-4,
                        "impedance_ohm": s["impedance_ohm"],
                        "microwave_index": s["microwave_index"],
                    }
                )
            return rows

        def check(candidates: list[dict]) -> list[dict]:
            return core("line-candidates", goal_file, json.dumps(candidates))

        best, journal = search(goal, simulate, check)
    result = {"goal": goal.name, "found": best is not None, "journal": journal}
    if best is None:
        return result
    return result | {
        "search_best": best,
        "drawn": drawn_result(ir, compiled["instance"], name, best, goal, guide),
    }


def drawn_result(ir, instance_name: str, name: str, best: dict, goal: LineGoal, guide) -> dict:
    """The winner on a finer mesh with its pads and tapers, at the length that then fits."""
    ir = ir.model_copy(deep=True)
    electrodes = ir.technology.electrodes[name]
    for key in SMALLEST_STEP_UM:
        setattr(electrodes, key, best[key])
    instance = next(i for i in ir.netlist.instances if i.name == instance_name)
    line = PushPullLine(ir, instance)
    pdk = ir.technology.model_dump(mode="json")
    solved = solve((pdk, pdk["electrodes"][name], FINAL))
    drawn = DrawnLine(line, solve_taper(ir, line, STATIONS, FINAL), SLICES)
    loss = guide["loss_db_per_cm"] + solved["metal_loss_db_per_cm"]
    length = longest(drawn, goal, loss)
    if length is None:
        return {"meets_goal": False}
    drawn.lengths[drawn.uniform] = length * 1e-6
    at_goal = drawn.at(
        goal.minimum_bandwidth_ghz * 1e9, source_ohm=goal.source_ohm, load_ohm=goal.load_ohm
    )
    return {
        "meets_goal": True,
        **{k: best[k] for k in SMALLEST_STEP_UM},
        "length_um": length,
        "vpi_v": half_wave_voltage(solved, length),
        "line_loss_db": loss * length * 1e-4,
        "response_at_goal_db": 20 * math.log10(at_goal["modulation"]),
        "highest_reflection_db": 20
        * math.log10(
            max(
                drawn.at(f * 1e9, source_ohm=goal.source_ohm, load_ohm=goal.load_ohm)["reflection"]
                for f in np.arange(1, goal.minimum_bandwidth_ghz + 0.5, 0.5)
            )
        ),
        **{k: solved[k] for k in ("impedance_ohm", "microwave_index", "metal_loss_db_per_cm")},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("goal", type=Path)
    parser.add_argument("--write", type=Path, help="JSON file for the result and its journal")
    args = parser.parse_args()
    require("meow")
    result = optimize(args.goal)
    if args.write:
        args.write.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "journal"}, indent=2))
    rejected = sum("rejected" in j for j in result["journal"])
    print(f"{len(result['journal']) - rejected} simulated, {rejected} rejected by the core")
    if not result.get("drawn", {}).get("meets_goal"):
        raise SystemExit("No candidate meets the goal")


if __name__ == "__main__":
    main()
