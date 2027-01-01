"""One simulated chip with fabrication errors, before and after its heaters are set.

The errors shift the compact models by derivatives solved from the cross-section
(`pdks/<pdk>.<section>.sensitivity.json`, scripts/process_sensitivity.py). Width, thickness and core
index are off by the same amount all over the chip; each guide's width is off by its own amount on
top. This is a model of a chip, not a chip.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from agentpic.backends.circuit import build_circuit
from agentpic.ir import EngineeringIR
from agentpic.pdk import component, coupled_length, coupled_share, optical_section

ROOT = Path(__file__).resolve().parents[2]


def sensitivities(ir: EngineeringIR) -> dict:
    name = component(ir, "waveguide").cell.cross_section
    path = ROOT / f"pdks/{ir.technology.name}.{name}.sensitivity.json"
    if not path.is_file():
        raise ValueError(f"No process sensitivities for {ir.technology.name} {name}")
    return json.loads(path.read_text())["per_unit"]


def with_errors(ir: EngineeringIR, errors: dict, per_unit: dict) -> EngineeringIR:
    """The same drawn chip, made by a process that is off by these errors."""
    made = ir.model_copy(deep=True)

    def change(quantity: str) -> float:
        return sum(errors[k] * per_unit[k][quantity] for k in per_unit)

    coupler = made.technology.components.get("ideal_coupler")
    law = coupler.coupling if coupler else None
    if law:
        lengths = {
            i.name: coupled_length(law, i.coupling_ratio)
            for i in made.netlist.instances
            if i.kind == "ideal_coupler"
        }
        law.per_um = [k + change("per_um") for k in law.per_um]
        for i in made.netlist.instances:
            if i.name in lengths:  # the drawn length stays; the share it gives does not
                share = coupled_share(law, lengths[i.name], law.design_wavelength_um)
                i.coupling_ratio = float(share)
    mode = optical_section(made).mode
    mode.effective_index += change("effective_index")
    mode.group_index += change("group_index")
    return made


def measure(
    ir: EngineeringIR,
    chip: dict,
    input_port: str,
    channels: list,
    limits: dict,
    solver_change: dict | None = None,
) -> dict:
    """Power of each channel at its output, with the design's phases and with the best allowed.

    `solver_change` shifts the models to what another solver finds for the same drawn guide.
    """
    from scipy.optimize import differential_evolution

    per_unit = sensitivities(ir)
    made = with_errors(ir, chip, per_unit)
    if solver_change:
        made = with_errors(made, {"solver": 1}, {"solver": solver_change})
    guides = sorted(
        (i for i in made.netlist.instances if i.kind in ("waveguide", "phase_shifter")),
        key=lambda i: i.name,
    )
    local = np.random.default_rng(chip["seed"]).normal(0, chip["local_width_nm"], len(guides))
    slope = per_unit["width_nm"]
    settings = {}
    for guide, error in zip(guides, local, strict=True):
        mode = optical_section(made, guide.kind).mode
        settings[guide.name] = {
            "neff": mode.effective_index + error * slope["effective_index"],
            "ng": mode.group_index + error * slope["group_index"],
        }
    model, _ = build_circuit(made)
    wavelengths = np.array([[c["wavelength_nm"] / 1000] for c in channels])
    heaters = [g for g in guides if g.kind == "phase_shifter"]

    def powers(phases: np.ndarray) -> np.ndarray:
        """Channels by settings, for one column of phases per setting."""
        # SAX needs one shape everywhere: every wavelength with every setting.
        grid = np.broadcast_to(wavelengths, (len(channels), phases.shape[1]))
        overrides = {k: dict(v) for k, v in settings.items()}
        for heater, row in zip(heaters, phases, strict=True):
            overrides[heater.name]["phase_rad"] = np.broadcast_to(row, grid.shape)
        found = model(wl=grid, **overrides)
        outputs = [
            np.asarray(found[(c["output_port"], input_port)])[i] for i, c in enumerate(channels)
        ]
        return np.abs(outputs) ** 2

    designed = np.array([[h.phase_control.phase_rad] for h in heaters]).reshape(len(heaters), 1)
    result = {"as_made": powers(designed)[:, 0].tolist(), "phases": {}}
    if not heaters:
        return {**result, "calibrated": result["as_made"]}
    heating = component(ir, "phase_shifter").heating
    per_rad = heating.half_wave_power_mw / math.pi
    bounds = []
    for h in heaters:
        hottest = limits["maximum_heater_rise_k"] * h.phase_control.active_length_um
        hottest /= 1000 * heating.heater_rise_k_per_w_per_m * per_rad
        bounds.append((0, min(2 * math.pi, limits["maximum_heater_mw"] / per_rad, hottest)))

    # A channel may ask for a share of the light; otherwise as much as possible must arrive.
    shares = [c.get("power") for c in channels]
    wanted = None if None in shares else np.array(shares)[:, None]

    def shortfall(phases: np.ndarray) -> np.ndarray:
        spent = phases.sum(axis=0) * per_rad / limits["maximum_heater_mw"]
        found = powers(phases)
        if wanted is None:
            off = 1 - found.min(axis=0)
        else:
            off = np.abs(found - wanted).max(axis=0)
        # Of settings that are nearly as good, the one with less heat.
        return off + 0.002 * spent + 10 * np.maximum(0, spent - 1)

    best = differential_evolution(
        shortfall, bounds, vectorized=True, updating="deferred", popsize=20, tol=1e-6, rng=0
    ).x
    scale = min(1, limits["maximum_heater_mw"] / max(1e-9, best.sum() * per_rad))
    best = best * scale
    return {
        **result,
        "calibrated": powers(best[:, None])[:, 0].tolist(),
        "phases": {h.name: float(p) for h, p in zip(heaters, best, strict=True)},
    }
