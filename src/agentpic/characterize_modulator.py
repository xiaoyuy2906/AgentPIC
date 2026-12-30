"""Characterize PDK electrodes as a Pockels modulator and record the evidence.

    uv run --group em python -m agentpic.characterize_modulator lnoi400 cpw_10_4 [--write]
    uv run --group em python -m agentpic.characterize_modulator lnoi400 rwg2500 [--write]

Every method is checked before its result is accepted: the field solver on the conformal-map
capacitance of a coplanar line, the mode solver on the analytic anisotropic slab and on a
cross-section FDTDX characterized independently, and the perturbation overlap on modes solved
again with a changed index. Results are simulations, not measurements.
"""

from __future__ import annotations

import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
from pathlib import Path

import numpy as np
from scipy.optimize import brentq
from scipy.special import ellipk

from agentpic.backends.electrostatics import EPS0_F_PER_M, graded_axis, solve_potential
from agentpic.backends.modes import film_outlines, fundamental_te, solve_modes
from agentpic.backends.planar_modes import solve as solve_planar
from agentpic.electro_optic import (
    conductor_loss_np_per_m,
    film_indices,
    index_change_per_volt,
    loaded_line,
    modulation_response,
    solve_modulator,
)
from agentpic.extras import require
from agentpic.ir import PhysicsConfiguration
from agentpic.materials import principal_indices

ROOT = Path(__file__).resolve().parents[2]
WAVELENGTH_UM = 1.55
WORKERS = 4
MODE_GRID_CHANGES = {"effective_index": 1e-3, "group_index": 5e-3}
# Propagation loss is not simulated. These are the values of the Luxtelligence lxt_pdk_gf
# compact models, by process and cross-section.
STATED_LOSS_DB_PER_CM = {
    "lnoi400": {"rwg1000": 0.2, "rwg2500": 0.2},
    "ltoi300": {"rwg900": 0.5, "rwg2500": 0.2},
}
LENGTHS_MM = (5.0, 7.5, 10.0, 15.0, 20.0)
OPTICAL_GRIDS_UM = (0.05, 0.035, 0.025)
STATIC_GRIDS_UM = (0.04, 0.02, 0.01)
CRITERIA = {
    "conformal_map_relative_error": 2e-3,
    "anisotropic_slab_index_error": 1e-3,
    "fdtdx_index_difference": 3e-3,
    "perturbation_relative_error": 0.01,
    "voltage_length_relative_change": 0.01,
    "line_constants_relative_change": 2e-3,
    "metal_loss_change_db_per_cm": 0.05,
}


def conformal_map_check(line: dict, permittivity: tuple[float, float]) -> dict:
    """Zero-thickness version of the line on an anisotropic half space."""
    a = line["signal_width_um"] / 2
    b = a + line["gap_um"]
    c = b + line["ground_width_um"]
    x, y = graded_axis(0, 1000, [a, b, c], 0.0125), graded_axis(-1000, 1000, [0], 0.0125)
    below = ((y[:-1] + y[1:]) / 2 < 0) * np.ones((len(x) - 1, 1))
    fixed = np.full((len(x), len(y)), np.nan)
    face = int(np.argmin(abs(y)))
    fixed[x <= a + 1e-9, face] = 1
    fixed[(x >= b - 1e-9) & (x <= c + 1e-9), face] = 0
    ex, ey = permittivity
    found = solve_potential(x, y, 1 + (ex - 1) * below, 1 + (ey - 1) * below, fixed)
    k = c / b * math.sqrt((b * b - a * a) / (c * c - a * a))
    exact = 2 * EPS0_F_PER_M * (1 + math.sqrt(ex * ey)) * ellipk(1 - k * k) / ellipk(k * k)
    value, exact = 4 * found["energy_j_per_m"], float(exact)
    return {"exact_f_per_m": exact, "found_f_per_m": value, "relative_error": value / exact - 1}


def slab_check(film: tuple, cladding: float, thickness: float, grid: float) -> dict:
    """The TE mode of an unbounded film sees only the index along its electric field."""
    wide = {"width_um": 100.0, "thickness_um": thickness}
    mode = fundamental_te(solve_modes(wide, WAVELENGTH_UM, film, cladding, grid))
    exact = solve_planar(
        PhysicsConfiguration(
            model_kind="layered_dielectric",
            wavelength_um=WAVELENGTH_UM,
            polarization="TE",
            layers=[{"thickness_um": thickness, "refractive_index": film[0]}],
            background_index=cladding,
            grid_step_um=0.01,
            padding_um=2.0,
            max_points=12000,
        ),
        reference=True,
    ).effective_index
    found = float(np.real(mode.neff))
    return {"analytic": exact, "found": found, "error": found - exact}


def fdtdx_check(grid: float) -> dict:
    """The mode solver against the independent time-domain characterization of another guide."""
    pdk = json.loads((ROOT / "pdks/sin_demo_v1.json").read_text())
    section = pdk["cross_sections"]["strip"]
    core, cladding = (
        principal_indices(pdk["materials"][section[k]], WAVELENGTH_UM)[0]
        for k in ("core_material", "cladding_material")
    )
    mode = fundamental_te(solve_modes(section, WAVELENGTH_UM, (core,) * 3, cladding, grid))
    found, other = float(np.real(mode.neff)), section["mode"]["effective_index"]
    return {
        "cross_section": "sin_demo_v1 strip",
        "fdtdx": other,
        "fde": found,
        "difference": found - other,
    }


def perturbation_check(pdk: dict, section: dict, grid: float) -> dict:
    """Overlap integral against the mode solved again, for a uniform transverse field.

    The field is far beyond breakdown so that the index moves well above solver noise; both
    signs are solved, which removes the second-order change.
    """
    film = pdk["materials"][section["core_material"]]
    ordinary, extraordinary = film_indices(section, film, WAVELENGTH_UM)
    cladding = principal_indices(pdk["materials"][section["cladding_material"]], WAVELENGTH_UM)[0]
    strong = 50.0
    eo = film["electro_optic"]
    de = -(extraordinary**3) * eo["r33_pm_per_v"] * 1e-6 * strong / 2
    do = -(ordinary**3) * eo["r13_pm_per_v"] * 1e-6 * strong / 2
    index = [
        fundamental_te(
            solve_modes(
                section,
                WAVELENGTH_UM,
                (extraordinary + s * de, ordinary + s * do, ordinary + s * do),
                cladding,
                grid,
            )
        )
        for s in (-1, 0, 1)
    ]
    direct = float(np.real(index[2].neff - index[0].neff)) / 2

    def uniform(x, y):
        return np.full((len(x), len(y)), strong), np.zeros((len(x), len(y)))

    overlap = sum(
        index_change_per_volt(
            index[1], film, (ordinary, extraordinary), film_outlines(section, 50), uniform
        ).values()
    )
    return {"solved_again": direct, "overlap": overlap, "relative_error": overlap / direct - 1}


def summary(result: dict) -> dict:
    return {k: v for k, v in result.items() if k not in ("mode", "static")}


def evaluate(job: tuple) -> dict:
    """One modulator solve in a worker process, without its fields."""
    pdk, line, options = job
    return summary(solve_modulator(pdk, line, **options))


def frequency_figures(result: dict, length_m: float, resistivity: float, group_index: float):
    """Response against frequency for a line ended in its own impedance."""

    def line_at(frequency: float) -> dict:
        loss = conductor_loss_np_per_m(
            result["vacuum_capacitance_f_per_m"],
            result["recessed_vacuum_capacitance_f_per_m"],
            result["recess_um"],
            result["impedance_ohm"],
            resistivity,
            frequency,
        )
        return loaded_line(result, loss, frequency)

    def decibels(frequency: float) -> float:
        line = line_at(frequency)
        response = modulation_response(
            frequency, length_m, line["loss_np_per_m"], line["microwave_index"] - group_index
        )
        return 20 * math.log10(response)

    low, high = 1e9, 500e9
    if decibels(low) < -3:
        bandwidth = None
    elif decibels(high) > -3:
        bandwidth = high
    else:
        bandwidth = brentq(lambda f: decibels(f) + 3, low, high, rtol=1e-6)
    return {"bandwidth_3db_hz": bandwidth, "at_50_ghz": line_at(50e9)}


def characterize(pdk: dict, name: str) -> dict:
    line = pdk["electrodes"][name]
    section = pdk["cross_sections"][line["cross_section"]]
    film = pdk["materials"][section["core_material"]]
    cladding = principal_indices(pdk["materials"][section["cladding_material"]], WAVELENGTH_UM)[0]
    ordinary, extraordinary = film_indices(section, film, WAVELENGTH_UM)
    static = film["static_permittivity"]
    # The reported solve comes first; every other one changes a single numerical setting.
    fine = OPTICAL_GRIDS_UM[-1]
    reference = {"optical_grid_um": fine, "static_grid_um": STATIC_GRIDS_UM[1]}
    cases = [
        reference,
        {**reference, "optical_grid_um": OPTICAL_GRIDS_UM[-2]},
        {**reference, "static_grid_um": STATIC_GRIDS_UM[0]},
        {**reference, "static_grid_um": STATIC_GRIDS_UM[2]},
        {**reference, "box_um": 2000.0},
        {**reference, "window_um": (7.0, 2.5, 3.0)},
        {**reference, "metal_grid_um": 0.0025},
    ]
    with ProcessPoolExecutor(WORKERS) as pool:
        runs = pool.map(evaluate, [(pdk, line, c) for c in cases])
        slab = pool.submit(
            slab_check,
            (extraordinary, ordinary, ordinary),
            cladding,
            section["thickness_um"],
            fine,
        )
        other = pool.submit(fdtdx_check, fine)
        group = pool.submit(group_index, pdk, section, fine)
        perturbed = pool.submit(perturbation_check, pdk, section, fine)
        runs = [{"settings": c, **r} for c, r in zip(cases, runs, strict=True)]
        checks = {
            "conformal_map": conformal_map_check(
                line, (static["extraordinary"], static["ordinary"])
            ),
            "anisotropic_slab": slab.result(),
            "fdtdx": other.result(),
            "perturbation": perturbed.result(),
        }
        optical_group_index = group.result()
    final = runs[0]

    def change(key: str) -> float:
        return max(abs(r[key] / final[key] - 1) for r in runs)

    changes = {
        k: change(k) for k in ("single_arm_vpi_length_v_cm", "microwave_index", "impedance_ohm")
    }
    metal_change = max(abs(r["metal_loss_db_per_cm"] - final["metal_loss_db_per_cm"]) for r in runs)
    passed = {
        "conformal_map": abs(checks["conformal_map"]["relative_error"])
        <= CRITERIA["conformal_map_relative_error"],
        "anisotropic_slab": abs(checks["anisotropic_slab"]["error"])
        <= CRITERIA["anisotropic_slab_index_error"],
        "fdtdx": abs(checks["fdtdx"]["difference"]) <= CRITERIA["fdtdx_index_difference"],
        "perturbation": abs(checks["perturbation"]["relative_error"])
        <= CRITERIA["perturbation_relative_error"],
        "voltage_length": changes["single_arm_vpi_length_v_cm"]
        <= CRITERIA["voltage_length_relative_change"],
        "line_constants": max(changes["microwave_index"], changes["impedance_ohm"])
        <= CRITERIA["line_constants_relative_change"],
        "metal_loss": metal_change <= CRITERIA["metal_loss_change_db_per_cm"],
    }
    resistivity = pdk["materials"][line["material"]]["resistivity_ohm_m"]["value"]
    return {
        "schema_version": "1.0",
        "pdk": pdk["name"],
        "electrodes": name,
        "inputs": {
            "line": {k: v for k, v in line.items() if k != "modulation"},
            "cross_section": {k: v for k, v in section.items() if k != "mode"},
            "materials": {
                n: pdk["materials"][n]
                for n in (section["core_material"], section["cladding_material"], line["material"])
            },
        },
        "versions": {n: version(n) for n in ("meow-sim", "tidy3d", "numpy", "scipy")},
        "criteria": CRITERIA,
        "checks": checks,
        "relative_changes": changes,
        "metal_loss_change_db_per_cm": metal_change,
        "runs": runs,
        "optical_group_index": optical_group_index,
        "lengths": [
            {
                "length_mm": length,
                "push_pull_vpi_v": final["single_arm_vpi_length_v_cm"] / 2 / (length / 10),
                **frequency_figures(final, length * 1e-3, resistivity, optical_group_index),
            }
            for length in LENGTHS_MM
        ],
        "modulation": {
            "reference_wavelength_um": WAVELENGTH_UM,
            "single_arm_vpi_length_v_cm": round(final["single_arm_vpi_length_v_cm"], 3),
            "microwave_index": round(final["microwave_index"], 4),
            "impedance_ohm": round(final["impedance_ohm"], 2),
            "metal_loss_db_per_cm": round(final["metal_loss_db_per_cm"], 4),
        },
        "passed": {k: bool(v) for k, v in passed.items()},
        "accepted": all(passed.values()),
    }


def group_index(pdk: dict, section: dict, grid: float = 0.035, step: float = 0.02) -> float:
    film = pdk["materials"][section["core_material"]]
    cladding = pdk["materials"][section["cladding_material"]]

    def index(wavelength: float) -> float:
        ordinary, extraordinary = film_indices(section, film, wavelength)
        modes = solve_modes(
            section,
            wavelength,
            (extraordinary, ordinary, ordinary),
            principal_indices(cladding, wavelength)[0],
            grid,
        )
        return float(np.real(fundamental_te(modes).neff))

    low, mid, high = (index(WAVELENGTH_UM + d) for d in (-step, 0.0, step))
    return mid - WAVELENGTH_UM * (high - low) / (2 * step)


def mode_solution(job: tuple) -> float:
    """Fundamental quasi-TE index of one cross-section, wavelength and grid."""
    pdk, section, wavelength, grid = job
    ordinary, extraordinary = film_indices(
        section, pdk["materials"][section["core_material"]], wavelength
    )
    cladding = principal_indices(pdk["materials"][section["cladding_material"]], wavelength)[0]
    film = (extraordinary, ordinary, ordinary)
    return float(
        np.real(fundamental_te(solve_modes(section, wavelength, film, cladding, grid)).neff)
    )


def characterize_mode(pdk: dict, name: str) -> dict:
    """Effective and group index of a rib without its electrodes, with the evidence for them."""
    section = {k: v for k, v in pdk["cross_sections"][name].items() if k != "mode"}
    step = 0.02
    wavelengths = [WAVELENGTH_UM + d for d in (-step, 0.0, step)]
    fine = OPTICAL_GRIDS_UM[-1]
    ordinary, extraordinary = film_indices(
        section, pdk["materials"][section["core_material"]], WAVELENGTH_UM
    )
    cladding = principal_indices(pdk["materials"][section["cladding_material"]], WAVELENGTH_UM)[0]
    with ProcessPoolExecutor(WORKERS) as pool:
        jobs = [(pdk, section, w, g) for g in OPTICAL_GRIDS_UM for w in wavelengths]
        found = pool.map(mode_solution, jobs)
        slab = pool.submit(
            slab_check,
            (extraordinary, ordinary, ordinary),
            cladding,
            section["thickness_um"],
            fine,
        )
        other = pool.submit(fdtdx_check, fine)
        found, slab, other = list(found), slab.result(), other.result()
    grids = []
    for k, grid in enumerate(OPTICAL_GRIDS_UM):
        low, mid, high = found[3 * k : 3 * k + 3]
        group = mid - WAVELENGTH_UM * (high - low) / (2 * step)
        grids.append({"grid_um": grid, "effective_index": mid, "group_index": group})
    passed = {
        "slab_validation": abs(slab["error"]) <= CRITERIA["anisotropic_slab_index_error"],
        "fdtdx": abs(other["difference"]) <= CRITERIA["fdtdx_index_difference"],
        **{
            f"{key}_grid_change": abs(grids[-1][key] - grids[-2][key]) <= limit
            for key, limit in MODE_GRID_CHANGES.items()
        },
    }
    return {
        "schema_version": "1.0",
        "pdk": pdk["name"],
        "cross_section": name,
        "method": (
            "Vector finite-difference modes from meow's local FDE solver; group index by central "
            "difference with material dispersion."
        ),
        "versions": {n: version(n) for n in ("meow-sim", "tidy3d", "numpy", "scipy")},
        "geometry": section,
        "materials": {
            n: pdk["materials"][n] for n in (section["core_material"], section["cladding_material"])
        },
        "criteria": {**CRITERIA, "grid_changes": MODE_GRID_CHANGES},
        "validation": slab,
        "fdtdx": other,
        "grids": grids,
        "mode": {
            "reference_wavelength_um": WAVELENGTH_UM,
            "effective_index": round(grids[-1]["effective_index"], 5),
            "group_index": round(grids[-1]["group_index"], 4),
        },
        "passed": passed,
        "accepted": all(passed.values()),
    }


def write_mode(pdk_file: Path, name: str, evidence: dict) -> None:
    """Record the indices; propagation loss is not simulated and keeps its stated value."""
    pdk = json.loads(pdk_file.read_text())
    path = mode_evidence_path(pdk["name"], name)
    loss = STATED_LOSS_DB_PER_CM[pdk["name"]][name]
    pdk["cross_sections"][name]["mode"] = {
        **evidence["mode"],
        "loss_db_per_cm": loss,
        "source": {
            "kind": "characterization",
            "reference": (
                f"meow {evidence['versions']['meow-sim']} FDE simulation of this cross-section "
                "from the PDK materials, not a measurement. The loss is not simulated: it is the "
                f"{loss} dB/cm of the Luxtelligence lxt_pdk_gf compact models "
                f"({pdk['name']}/models.py)."
            ),
            "calibrated": False,
            "evidence": str(path.relative_to(ROOT)),
        },
    }
    pdk_file.write_text(json.dumps(pdk, indent=2, ensure_ascii=False) + "\n")


def mode_evidence_path(pdk: str, name: str) -> Path:
    return ROOT / "pdks" / f"{pdk}.{name}.characterization.json"


def evidence_path(pdk: str, name: str) -> Path:
    return ROOT / "pdks" / f"{pdk}.{name}.modulation.json"


def write_pdk(pdk_file: Path, name: str, evidence: dict) -> None:
    pdk = json.loads(pdk_file.read_text())
    pdk["electrodes"][name]["modulation"] = {
        **evidence["modulation"],
        "source": {
            "kind": "characterization",
            "reference": (
                f"Quasi-static finite elements and meow {evidence['versions']['meow-sim']} FDE "
                "modes with a first-order Pockels overlap, from the PDK geometry and materials. "
                "A simulation, not a measurement."
            ),
            "calibrated": False,
            "evidence": str(evidence_path(pdk["name"], name).relative_to(ROOT)),
        },
    }
    pdk_file.write_text(json.dumps(pdk, indent=2, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdk")
    parser.add_argument("name", help="electrodes, or a rib cross-section for its mode")
    parser.add_argument("--write", action="store_true", help="update the PDK model")
    args = parser.parse_args()
    require("meow")
    pdk_file = ROOT / "pdks" / f"{args.pdk}.json"
    pdk = json.loads(pdk_file.read_text())
    if args.name in pdk["cross_sections"]:
        evidence = characterize_mode(pdk, args.name)
        target, write = mode_evidence_path(args.pdk, args.name), write_mode
    else:
        evidence = characterize(pdk, args.name)
        target, write = evidence_path(args.pdk, args.name), write_pdk
    target.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n")
    shown = ("mode", "grids", "modulation", "lengths", "checks", "passed", "accepted")
    print(json.dumps({k: evidence[k] for k in shown if k in evidence}, indent=1))
    if not evidence["accepted"]:
        raise SystemExit("Characterization failed its acceptance criteria; PDK left unchanged")
    if args.write:
        write(pdk_file, args.name, evidence)


if __name__ == "__main__":
    main()
