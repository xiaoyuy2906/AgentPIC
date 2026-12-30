"""Voltage and bandwidth of a drawn electro-optic line as made, with process errors.

Pads and tapers belong to the electrodes, not to the length, so cross-sections that were solved
for one stored design (`docs/data/*.frequency.json`) serve every length of the same electrodes.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from agentpic.frequency_response import FREQUENCIES_HZ, DrawnLine, bandwidth_hz
from agentpic.ir import EngineeringIR
from agentpic.push_pull import PushPullLine

ROOT = Path(__file__).resolve().parents[2]


def solved_stations(electrodes: str) -> list[dict]:
    for path in sorted((ROOT / "docs/data").glob("*.frequency.json")):
        stored = json.loads(path.read_text())
        if stored["electrodes"] == electrodes:
            return stored["stations"]
    raise ValueError(f"No solved cross-sections for the electrodes {electrodes}")


def measure(ir: EngineeringIR, efficiency: float, metal_resistance: float) -> dict:
    """`efficiency` scales the phase per volt, `metal_resistance` the resistance of the metal."""
    instance = next(i for i in ir.netlist.instances if i.kind == "electro_optic_line")
    line = PushPullLine(ir, instance)
    stations = [
        s
        | {
            "root_hertz_loss": s["root_hertz_loss"] * math.sqrt(metal_resistance),
            "dc_resistance_ohm_per_m": s["dc_resistance_ohm_per_m"] * metal_resistance,
        }
        for s in solved_stations(instance.voltage_control.electrodes)
    ]
    found = bandwidth_hz(FREQUENCIES_HZ, DrawnLine(line, stations).sweep()["modulation"])
    single_arm = line.electrodes.modulation.single_arm_vpi_length_v_cm
    return {
        "half_wave_voltage_v": single_arm * 1e4 / (2 * instance.length_um) / efficiency,
        "bandwidth_ghz": None if found is None else found / 1e9,
    }
