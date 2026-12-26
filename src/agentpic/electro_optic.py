"""Pockels modulation of a guide between coplanar electrodes, from PDK data.

The applied field comes from the quasi-static solver, the optical mode from the FDE solver
(ADR-011), and the index change per volt from first-order perturbation theory with the full
Pockels tensor of a 3m crystal. Supported orientation: optic axis across the guide and guide
along crystal y (x-cut), so the applied transverse and vertical fields act along crystal z and x.
"""

from __future__ import annotations

import math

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
from agentpic.materials import principal_indices

C_M_PER_S = 299792458.0
MU0_H_PER_M = 4e-7 * math.pi


def electrode_boxes(line: dict, outer_um: float | None = None) -> list[tuple]:
    """Metal boxes (x_min, x_max, y_min, y_max) with the signal conductor centred at 0."""
    a = line["signal_width_um"] / 2
    b = a + line["gap_um"]
    c = b + line["ground_width_um"] if outer_um is None else outer_um
    low, high = line["height_um"], line["height_um"] + line["thickness_um"]
    return [(-a, a, low, high), (b, c, low, high), (-c, -b, low, high)]


def applied_field(
    pdk: dict,
    line: dict,
    grid_um: float,
    *,
    box_um: float = 1000.0,
    vacuum: bool = False,
    recess_um: float = 0.0,
) -> dict:
    """Field for 1 V on the signal conductor, on the half of the line with x ≥ 0.

    `vacuum` replaces every dielectric by vacuum; `recess_um` moves every metal face inwards.
    """
    section = pdk["cross_sections"][line["cross_section"]]
    film = pdk["materials"][section["core_material"]]["static_permittivity"]
    cladding = pdk["materials"][section["cladding_material"]]["static_permittivity"]["value"]
    signal, ground, _ = electrode_boxes(line)
    r = recess_um
    signal = (0.0, signal[1] - r, signal[2] + r, signal[3] - r)
    ground = (ground[0] + r, ground[1] - r, ground[2] + r, ground[3] - r)
    centre = (line["signal_width_um"] + line["gap_um"]) / 2
    outlines = [[(px + centre, py) for px, py in o] for o in film_outlines(section, 2 * box_um)]
    lower, upper = -line["lower_cladding_um"], line["upper_cladding_um"]
    near = [p for o in outlines for p in o if 0 < p[0] < box_um]
    # Corners closer together than the grid would only add slivers, not accuracy.
    xs = thin([signal[1], ground[0], ground[1], *(p[0] for p in near)], grid_um / 2)
    ys = thin([0.0, lower, upper, *signal[2:], *(p[1] for p in near)], grid_um / 2)
    x = graded_axis(0.0, box_um, xs, grid_um)
    y = graded_axis(-box_um, box_um, ys, grid_um)
    middle = (y[:-1] + y[1:]) / 2
    layers = np.where(
        middle < lower, line["substrate_permittivity"], np.where(middle < upper, cladding, 1.0)
    )
    fill = np.zeros((len(x) - 1, len(y) - 1))
    rows = (middle > 0) & (middle < section["thickness_um"])
    fill[:, rows] = fill_fraction(
        outlines, (x[:-1], x[1:]), (y[:-1][rows], y[1:][rows]), samples=10
    )
    if vacuum:
        eps_x = eps_y = np.ones_like(fill)
    else:
        eps_x = layers[None, :] * (1 - fill) + film["extraordinary"] * fill
        eps_y = layers[None, :] * (1 - fill) + film["ordinary"] * fill
    fixed = np.full((len(x), len(y)), np.nan)
    tiny = 1e-9
    for (x0, x1, y0, y1), volts in ((signal, 1.0), (ground, 0.0)):
        inside = np.ix_((x >= x0 - tiny) & (x <= x1 + tiny), (y >= y0 - tiny) & (y <= y1 + tiny))
        fixed[inside] = volts
    solution = solve_potential(x, y, eps_x, eps_y, fixed)
    # W = C V² / 2, and the other half of the line stores as much again.
    return {
        "x": x,
        "y": y,
        "ex": solution["ex"],
        "ey": solution["ey"],
        "guide_centre_um": centre,
        "capacitance_f_per_m": 4 * solution["energy_j_per_m"],
    }


def thin(points: list[float], spacing: float) -> list[float]:
    """Drop points closer than `spacing` to an earlier one; the first given ones win."""
    kept: list[float] = []
    for p in points:
        if all(p == q or abs(p - q) >= spacing for q in kept):
            kept.append(p)
    return kept


def line_constants(loaded_f_per_m: float, vacuum_f_per_m: float) -> dict:
    """Quasi-static microwave index and impedance of a lossless line."""
    return {
        "microwave_index": math.sqrt(loaded_f_per_m / vacuum_f_per_m),
        "impedance_ohm": 1 / (C_M_PER_S * math.sqrt(loaded_f_per_m * vacuum_f_per_m)),
    }


def conductor_loss_np_per_m(
    vacuum_f_per_m: float,
    recessed_f_per_m: float,
    recess_um: float,
    impedance_ohm: float,
    resistivity_ohm_m: float,
    frequency_hz: float,
) -> float:
    """Wheeler's incremental-inductance rule; needs metal several skin depths thick."""
    surface_resistance = math.sqrt(math.pi * frequency_hz * MU0_H_PER_M * resistivity_ohm_m)
    inductance = [1 / (C_M_PER_S**2 * c) for c in (vacuum_f_per_m, recessed_f_per_m)]
    slope = (inductance[1] - inductance[0]) / (recess_um * 1e-6)
    return surface_resistance * slope / (2 * impedance_ohm * MU0_H_PER_M)


def loaded_line(constants: dict, loss_np_per_m: float, frequency_hz: float) -> dict:
    """Line constants with the conductor's internal inductance, whose reactance equals its
    resistance when the metal is several skin depths thick."""
    index, impedance = constants["microwave_index"], constants["impedance_ohm"]
    resistance = 2 * loss_np_per_m * impedance
    inductance = impedance * index / C_M_PER_S
    raised = math.sqrt(1 + resistance / (2 * math.pi * frequency_hz * inductance))
    return {
        "microwave_index": index * raised,
        "impedance_ohm": impedance * raised,
        "loss_np_per_m": loss_np_per_m / raised,
    }


def modulation_response(
    frequency_hz: float, length_m: float, loss_np_per_m: float, index_difference: float
) -> float:
    """|Phase modulation| relative to low frequency, for a line ended in its own impedance."""
    exponent = length_m * complex(
        loss_np_per_m, 2 * math.pi * frequency_hz * index_difference / C_M_PER_S
    )
    if abs(exponent) < 1e-9:
        return 1.0
    return abs((1 - np.exp(-exponent)) / exponent)


def index_change_per_volt(mode, material: dict, indices: tuple, outlines: list, field) -> dict:
    """First-order change of effective index for the applied field `field(x, y)` in V/µm.

    δn_eff = c ε0 ∫E*·δε·E dA / (2 ∫Re(E×H*)·z dA), δε = -ε δη ε, δη from the Pockels tensor.
    """
    ordinary, extraordinary = indices
    eo = material["electro_optic"]
    r = {k: eo[f"r{k}_pm_per_v"] * 1e-6 for k in ("13", "22", "33", "51")}  # µm/V
    x, y = np.asarray(mode.mesh.x), np.asarray(mode.mesh.y)
    dx, dy, ddx, ddy = np.diff(x), np.diff(y), dual_steps(x), dual_steps(y)
    xc, yc = (x[:-1] + x[1:]) / 2, (y[:-1] + y[1:]) / 2
    xd = (x[:-1] - np.concatenate([[0], dx[:-1] / 2]), x[:-1] + dx / 2)
    yd = (y[:-1] - np.concatenate([[0], dy[:-1] / 2]), y[:-1] + dy / 2)
    cells_x, cells_y = (x[:-1], x[1:]), (y[:-1], y[1:])

    def integral(values, px, py, edges_x, edges_y, areas, component):
        weight = fill_fraction(outlines, edges_x, edges_y) * areas
        return float(np.sum(values * weight * field(px, py)[component]))

    # Each squared component on its own Yee cells.
    ex2 = integral(np.abs(mode.Ex) ** 2, xc, y[:-1], cells_x, yd, dx[:, None] * ddy[None, :], 0)
    ey2 = integral(np.abs(mode.Ey) ** 2, x[:-1], yc, xd, cells_y, ddx[:, None] * dy[None, :], 0)
    ez2 = integral(np.abs(mode.Ez) ** 2, x[:-1], y[:-1], xd, yd, ddx[:, None] * ddy[None, :], 0)
    # Mixed products at cell centres.
    ex = (mode.Ex + np.roll(mode.Ex, -1, axis=1)) / 2
    ey = (mode.Ey + np.roll(mode.Ey, -1, axis=0)) / 2
    ez = (mode.Ez + np.roll(mode.Ez, -1, axis=0)) / 2
    ez = (ez + np.roll(ez, -1, axis=1)) / 2
    area = dx[:, None] * dy[None, :]
    exy = integral(2 * np.real(np.conj(ex) * ey), xc, yc, cells_x, cells_y, area, 1)
    eyz = integral(2 * np.real(np.conj(ey) * ez), xc, yc, cells_x, cells_y, area, 1)
    o2, e2 = ordinary**2, extraordinary**2
    terms = {
        "r33": -(e2**2) * r["33"] * ex2,
        "r13": -(o2**2) * r["13"] * (ey2 + ez2),
        "r51": -o2 * e2 * r["51"] * exy,
        "r22": o2**2 * r["22"] * eyz,
    }
    scale = C_M_PER_S * EPS0_F_PER_M / (2 * guided_power(mode))
    return {k: v * scale for k, v in terms.items()}


def film_indices(section: dict, material: dict, wavelength_um: float) -> tuple:
    if section.get("optic_axis") != "transverse" or material["model"] != "uniaxial_sellmeier":
        raise ValueError("Only a uniaxial core with its optic axis across the guide is supported")
    ordinary, extraordinary = principal_indices(material, wavelength_um)
    return ordinary, extraordinary


def lookup(static: dict):
    """The applied field at guide-centred points, from the cell each point lies in."""

    def field(px, py):
        i = np.clip(
            np.searchsorted(static["x"], np.asarray(px) + static["guide_centre_um"]) - 1, 0, None
        )
        j = np.searchsorted(static["y"], np.asarray(py)) - 1
        return static["ex"][np.ix_(i, j)], static["ey"][np.ix_(i, j)]

    return field


def solve_modulator(
    pdk: dict,
    line: dict,
    *,
    optical_grid_um: float = 0.03,
    static_grid_um: float = 0.02,
    metal_grid_um: float = 0.005,
    box_um: float = 1000.0,
    window_um: tuple[float, float, float] = (5.5, 2.0, 2.5),
    with_metal: bool = True,
) -> dict:
    """Voltage-length product, optical metal loss and line constants of one electrode design."""
    section = pdk["cross_sections"][line["cross_section"]]
    film = pdk["materials"][section["core_material"]]
    cladding = pdk["materials"][section["cladding_material"]]
    metal = pdk["materials"][line["material"]]
    wavelength = line.get("wavelength_um", 1.55)
    ordinary, extraordinary = film_indices(section, film, wavelength)
    static = applied_field(pdk, line, static_grid_um, box_um=box_um)
    vacuum = applied_field(pdk, line, static_grid_um, box_um=box_um, vacuum=True)
    recess = min(0.02, line["thickness_um"] / 20)
    recessed = applied_field(
        pdk, line, static_grid_um, box_um=box_um, vacuum=True, recess_um=recess
    )
    half = window_um[0]
    boxes = []
    if with_metal:
        low, high = line["height_um"], line["height_um"] + line["thickness_um"]
        inner = line["gap_um"] / 2
        if inner < half:
            boxes = [(-half, -inner, low, high), (inner, half, low, high)]
    indices = (extraordinary, ordinary, ordinary)
    surround = principal_indices(cladding, wavelength)[0]
    bare = None
    if boxes:
        alone = solve_modes(section, wavelength, indices, surround, 0.05, window_um=window_um)
        bare = float(np.real(fundamental_te(alone).neff))
    modes = solve_modes(
        section,
        wavelength,
        indices,
        surround,
        optical_grid_um,
        target_index=bare,
        metals=boxes,
        metal_index=complex(metal["n"], metal["k"]),
        metal_grid_um=metal_grid_um,
        window_um=window_um,
    )
    mode = fundamental_te(modes, near=bare)
    outlines = film_outlines(section, 10 * half)
    terms = index_change_per_volt(mode, film, (ordinary, extraordinary), outlines, lookup(static))
    change = sum(terms.values())
    constants = line_constants(static["capacitance_f_per_m"], vacuum["capacitance_f_per_m"])
    return {
        "effective_index": float(np.real(mode.neff)),
        "metal_loss_db_per_cm": float(
            40 * math.pi * math.log10(math.e) * abs(np.imag(mode.neff)) / wavelength * 1e4
        ),
        "index_change_per_volt": change,
        "terms": terms,
        "single_arm_vpi_length_v_cm": wavelength / (2 * abs(change)) * 1e-4,
        "capacitance_f_per_m": static["capacitance_f_per_m"],
        "vacuum_capacitance_f_per_m": vacuum["capacitance_f_per_m"],
        "recessed_vacuum_capacitance_f_per_m": recessed["capacitance_f_per_m"],
        "recess_um": recess,
        **constants,
        "mode": mode,
        "static": static,
    }
