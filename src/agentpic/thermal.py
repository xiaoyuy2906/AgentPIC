"""Heater above a guide: power for a half-wave phase shift and the heater's temperature.

    uv run --group em python -m agentpic.thermal sin_demo_v1 phase_shifter [--write]

Steady heat conduction over the cross-section, div(k grad T) = 0, is the equation of the electric
field between electrodes, so the same scikit-fem solution serves with conductivity for
permittivity. The mode comes from the FDE solver and the index change from first-order
perturbation theory. The bottom of the substrate is held at 0 K rise; the open top loses nothing.
Ends of the heater, contacts, neighbours and air flow are left out.
"""

from __future__ import annotations

import argparse
import json
from importlib.metadata import version
from pathlib import Path

import numpy as np

from agentpic.backends.electrostatics import EPS0_F_PER_M, graded_axis, solve_potential
from agentpic.backends.modes import (
    dual_steps,
    fill_fraction,
    film_outlines,
    fundamental_te,
    guided_power,
    solve_modes,
)
from agentpic.materials import sellmeier_index

ROOT = Path(__file__).resolve().parents[2]
C_M_PER_S = 299792458.0
AIR_W_PER_M_K = 0.026
REFERENCE = {"thermal_grid_um": 0.05, "optical_grid_um": 0.03, "box_um": 300.0}
FINER = (
    {**REFERENCE, "thermal_grid_um": 0.025},
    {**REFERENCE, "optical_grid_um": 0.015},
    {**REFERENCE, "box_um": 700.0},
)
CRITERION = 0.02  # largest relative change of the power when one setting is refined


def temperature(core, core_k, cladding_k, heater_width_um, heating, *, grid_um, box_um):
    """Temperature rise for 1 W per metre of heater, on the half with x ≥ 0; y = 0 is the
    lower face of the core."""
    width, height = core
    low = height + heating["gap_um"]
    top = low + heating["thickness_um"]
    bottom = -heating["lower_cladding_um"]
    x = graded_axis(0.0, box_um, [width / 2, heater_width_um / 2], grid_um)
    y = graded_axis(bottom - box_um, top, [bottom, 0.0, height, low], grid_um)
    xc, yc = (x[1:] + x[:-1]) / 2, (y[1:] + y[:-1]) / 2
    k = np.where(yc < bottom, heating["substrate_conductivity_w_per_m_k"], cladding_k)
    k = k[None, :] * np.ones((len(xc), 1))
    k[np.ix_(xc < width / 2, (yc > 0) & (yc < height))] = core_k
    k[np.ix_(xc > heater_width_um / 2, yc > low)] = AIR_W_PER_M_K
    fixed = np.full((len(x), len(y)), np.nan)
    fixed[:, 0] = 0
    # Metal conducts so well that the heater has one temperature.
    fixed[np.ix_(x <= heater_width_um / 2 + 1e-9, y >= low - 1e-9)] = 1
    solution = solve_potential(x, y, k, k, fixed)
    # Q = ∫ k |grad T|² for a rise of 1 K; the other half carries as much again.
    power = 4 * solution["energy_j_per_m"] / EPS0_F_PER_M
    return x, y, solution["potential"] / power, 1 / power


def index_change(mode, section: dict, indices, slopes, field) -> float:
    """δn_eff = c ε0 ∫ 2 n δn |E|² dA / (2 ∫ Re(E × H*)·z dA), with δn = dn/dT T."""
    from scipy.interpolate import RegularGridInterpolator

    x, y = np.asarray(mode.mesh.x), np.asarray(mode.mesh.y)
    dx, dy, ddx, ddy = np.diff(x), np.diff(y), dual_steps(x), dual_steps(y)
    xc, yc = (x[1:] + x[:-1]) / 2, (y[1:] + y[:-1]) / 2
    xd = (x[:-1] - np.concatenate([[0], dx[:-1] / 2]), x[:-1] + dx / 2)
    yd = (y[:-1] - np.concatenate([[0], dy[:-1] / 2]), y[:-1] + dy / 2)
    cells_x, cells_y = (x[:-1], x[1:]), (y[:-1], y[1:])
    outlines = film_outlines(section, 50)
    core, cladding = (2 * n * slope for n, slope in zip(indices, slopes, strict=True))
    look_up = RegularGridInterpolator(field[:2], field[2])

    def integral(values, px, py, edges_x, edges_y, widths, heights):
        at = np.meshgrid(np.abs(px), np.minimum(py, field[1][-1]), indexing="ij")
        fill = fill_fraction(outlines, edges_x, edges_y)
        weight = (fill * core + (1 - fill) * cladding) * widths[:, None] * heights[None, :]
        return float(np.sum(np.abs(values) ** 2 * weight * look_up(np.stack(at, axis=-1))))

    # Each component on its own Yee cells.
    total = (
        integral(mode.Ex, xc, y[:-1], cells_x, yd, dx, ddy)
        + integral(mode.Ey, x[:-1], yc, xd, cells_y, ddx, dy)
        + integral(mode.Ez, x[:-1], y[:-1], xd, yd, ddx, ddy)
    )
    return C_M_PER_S * EPS0_F_PER_M * total / (2 * guided_power(mode))


def solve_heater(inputs: dict, *, thermal_grid_um, optical_grid_um, box_um) -> dict:
    section, heating = inputs["cross_section"], inputs["heating"]
    core, cladding = (
        inputs["materials"][section[k]] for k in ("core_material", "cladding_material")
    )
    wavelength = heating["reference_wavelength_um"]
    indices = [sellmeier_index(m["terms"], wavelength) for m in (core, cladding)]
    *field, rise = temperature(
        (section["width_um"], section["thickness_um"]),
        core["thermal"]["conductivity_w_per_m_k"],
        cladding["thermal"]["conductivity_w_per_m_k"],
        inputs["heater_width_um"],
        heating,
        grid_um=thermal_grid_um,
        box_um=box_um,
    )
    mode = fundamental_te(
        solve_modes(section, wavelength, (indices[0],) * 3, indices[1], optical_grid_um)
    )
    slopes = [m["thermal"]["index_per_k"] for m in (core, cladding)]
    change = index_change(mode, section, indices, slopes, field)
    # Phase 2π/λ · change · (P/L) · L = π, so the length drops out. µm times W/m is µW.
    return {
        "half_wave_power_mw": wavelength / 2 / change * 1e-3,
        "heater_rise_k_per_w_per_m": rise,
    }


def model_inputs(pdk: dict, kind: str) -> dict:
    """Everything the result depends on, without the result itself."""
    component = pdk["components"][kind]
    section = pdk["cross_sections"][component["cell"]["cross_section"]]
    if section.get("slab_thickness_um") or section.get("sidewall_angle_deg", 90) != 90:
        raise ValueError("Only guides with vertical walls and no slab are supported")
    names = (section["core_material"], section["cladding_material"])
    results = ("half_wave_power_mw", "heater_rise_k_per_w_per_m", "source")
    return {
        "cross_section": {
            k: section[k]
            for k in ("width_um", "thickness_um", "core_material", "cladding_material")
        },
        "heater_width_um": pdk["cross_sections"][component["cell"]["actuator_cross_section"]][
            "width_um"
        ],
        "heating": {k: v for k, v in component["heating"].items() if k not in results},
        "materials": {
            n: {
                "terms": pdk["materials"][n]["terms"],
                "thermal": {
                    k: v for k, v in pdk["materials"][n]["thermal"].items() if k != "source"
                },
            }
            for n in names
        },
    }


def characterize(pdk: dict, kind: str) -> dict:
    inputs = model_inputs(pdk, kind)
    reference = solve_heater(inputs, **REFERENCE)
    runs = [{"settings": s, **solve_heater(inputs, **s)} for s in FINER]
    change = max(abs(r["half_wave_power_mw"] / reference["half_wave_power_mw"] - 1) for r in runs)
    return {
        "pdk": pdk["name"],
        "component": kind,
        "inputs": inputs,
        "versions": {p: version(p) for p in ("scikit-fem", "meow-sim")},
        "reference": {"settings": REFERENCE, **reference},
        "refined": runs,
        "largest_relative_change": change,
        "criterion": CRITERION,
        "accepted": change <= CRITERION,
        "model": {
            "half_wave_power_mw": round(reference["half_wave_power_mw"], 1),
            "heater_rise_k_per_w_per_m": round(reference["heater_rise_k_per_w_per_m"], 3),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdk")
    parser.add_argument("component")
    parser.add_argument("--write", action="store_true", help="store the evidence and the model")
    args = parser.parse_args()
    file = ROOT / f"pdks/{args.pdk}.json"
    pdk = json.loads(file.read_text())
    result = characterize(pdk, args.component)
    print(json.dumps(result, indent=1))
    if not result["accepted"]:
        raise SystemExit("The result still depends on the grid or the box")
    if args.write:
        evidence = f"pdks/{args.pdk}.{args.component}.heating.json"
        (ROOT / evidence).write_text(json.dumps(result, indent=2) + "\n")
        pdk["components"][args.component]["heating"] |= {
            **result["model"],
            "source": {
                "kind": "characterization",
                "reference": "scikit-fem heat conduction and meow mode solution over the "
                "cross-section (agentpic.thermal). A simulation, not a measurement.",
                "calibrated": False,
                "evidence": evidence,
            },
        }
        file.write_text(json.dumps(pdk, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
