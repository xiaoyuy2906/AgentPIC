"""How much of a fibre's light the narrowed end of a guide takes up, for a range of widths.

    uv run --group em python -m agentpic.fibre_tip goals/<goal>.json [--write FILE]

meow solves the mode of each tip and this module integrates its overlap with the fibre's
Gaussian beam. The TypeScript core (`fibre-tip.ts`) says which widths to solve, picks one that
survives the width error, and alone decides whether the goal is met. Reflection at the facet and
the taper that follows are not included.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from agentpic.extras import require
from agentpic.materials import sellmeier_index
from agentpic.optimize_line import core

GRID_UM, FINER_UM = 0.03, 0.02


def beam_overlap(mode, diameter_um: float, height_um: float) -> float:
    """Power overlap of a quasi-TE mode with a Gaussian beam centred at a height above y = 0.

    With E and H of the mode and a flat beam g: (∫gE ∫gH) / (∫g² ∫EH), at most 1.
    """
    from agentpic.backends.modes import dual_steps

    x, y = np.asarray(mode.mesh.x), np.asarray(mode.mesh.y)
    centre = (x[1:] + x[:-1]) / 2
    area = np.diff(x)[:, None] * dual_steps(y)[None, :]
    distance = centre[:, None] ** 2 + (y[None, :-1] - height_um) ** 2
    beam = np.exp(-distance / (diameter_um / 2) ** 2)
    electric, magnetic = np.real(mode.Ex), np.real(mode.Hy)
    taken = np.sum(beam * electric * area) * np.sum(beam * magnetic * area)
    return float(taken / (np.sum(beam**2 * area) * np.sum(electric * magnetic * area)))


def solve_tip(job: tuple) -> dict:
    from agentpic.backends.modes import fundamental_te, solve_modes

    width, thickness, film, cladding, wavelength, diameter, grid = job
    section = {"width_um": width, "thickness_um": thickness, "sidewall_angle_deg": 90}
    half = max(6.0, 2.4 * diameter)
    modes = solve_modes(
        section, wavelength, film, cladding, grid, window_um=(half, half, half), num_modes=2
    )
    mode = fundamental_te(modes)
    return {
        "width_um": width,
        "effective_index": float(np.real(mode.neff)),
        "overlap": min(1.0, beam_overlap(mode, diameter, thickness / 2)),
    }


def scan(compiled: dict, workers: int) -> dict:
    goal, film = compiled["goal"], compiled["film"]
    wavelength = goal["wavelength_um"]
    ordinary = sellmeier_index(film["ordinary_terms"], wavelength)
    # The optic axis lies across the guide, along the electric field of its TE mode.
    indices = (sellmeier_index(film["extraordinary_terms"], wavelength), ordinary, ordinary)
    cladding = sellmeier_index(compiled["cladding"]["terms"], wavelength)

    def jobs(widths, grid):
        shared = (compiled["thickness_um"], indices, cladding, wavelength)
        return [(w, *shared, goal["mode_field_diameter_um"], grid) for w in widths]

    with ProcessPoolExecutor(workers) as pool:
        tips = list(pool.map(solve_tip, jobs(compiled["widths_um"], GRID_UM)))
        # Any of the few best may be chosen by the core, so all of them are solved again.
        order = sorted(tips[1:-1], key=lambda t: -t["overlap"])[:3]
        finer = list(pool.map(solve_tip, jobs([t["width_um"] for t in order], FINER_UM)))
    return {
        "cladding_index": cladding,
        "grid_um": GRID_UM,
        "tips": tips,
        "finer_grid_um": FINER_UM,
        "finer": finer,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("goal", type=Path)
    parser.add_argument("--write", type=Path, help="JSON file for the scan and the verdict")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    require("meow")
    found = scan(core("fibre-tip-goal", args.goal), args.workers)
    verdict = core("fibre-tip-result", args.goal, json.dumps(found))
    if args.write:
        args.write.write_text(json.dumps({"scan": found, "result": verdict}, indent=1) + "\n")
    print(json.dumps(verdict, indent=1))
    if not verdict["meets_goal"]:
        raise SystemExit("No tip in this range meets the goal")


if __name__ == "__main__":
    main()
