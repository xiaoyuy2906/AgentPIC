"""Frequency response of a drawn push-pull modulator, with its pads, tapers and terminations.

    uv run --group em python -m agentpic.frequency_response runs/<run> [--write NAME]

The electrodes are short quasi-TEM lines joined end to end between a source and a load. Impedance,
microwave index, conductor loss and phase per volt are solved on cross-sections along the pad
taper and interpolated in between. Skin-effect and direct-current resistance add as a root sum
of squares, which bridges the range where the metal is about a skin depth thick. The phase collected by light that travels with the wave is
integrated over the forward and backward voltage. Not included: dielectric and radiation loss,
the probe itself, and three-dimensional fields at the pad ends and in the taper.
"""

from __future__ import annotations

import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from agentpic.electro_optic import C_M_PER_S, conductor_loss_np_per_m, solve_modulator
from agentpic.extras import require
from agentpic.ir import EngineeringIR
from agentpic.push_pull import PushPullLine

ROOT = Path(__file__).resolve().parents[2]
STATIONS = 9
SLICES = 120
WORKERS = 4
FREQUENCIES_HZ = np.concatenate([[0.1e9, 0.5e9], np.arange(1, 201) * 1e9])
LINE_KEYS = (
    "impedance_ohm",
    "microwave_index",
    "single_arm_vpi_length_v_cm",
    "root_hertz_loss",
    "dc_resistance_ohm_per_m",
)


def dc_resistance_ohm_per_m(line: dict, resistivity_ohm_m: float) -> float:
    """Signal conductor in series with the two grounds in parallel."""
    widths = 1 / line["signal_width_um"] + 1 / (2 * line["ground_width_um"])
    return resistivity_ohm_m * widths / (line["thickness_um"] * 1e-12)


def line_response(
    frequency_hz: float,
    lengths_m: np.ndarray,
    impedance_ohm: np.ndarray,
    propagation_per_m: np.ndarray,
    phase_per_volt_m: np.ndarray,
    group_index: np.ndarray,
    source_ohm: float = 50.0,
    load_ohm: float = 50.0,
) -> dict:
    """Phase modulation of light through cascaded lines, relative to a lossless line at DC.

    All arrays run from source to load. The voltage in a section is A e^(-γz) + B e^(γz); light
    entering at time zero meets it with the extra phase ω n_g z / c.
    """
    omega = 2 * math.pi * frequency_hz
    # Voltage and current at each section's input, for one volt at the load.
    volts, amps = 1.0 + 0j, 1.0 / load_ohm + 0j
    inputs = []
    for length, z, gamma in zip(
        lengths_m[::-1], impedance_ohm[::-1], propagation_per_m[::-1], strict=True
    ):
        c, s = np.cosh(gamma * length), np.sinh(gamma * length)
        volts, amps = c * volts + z * s * amps, s / z * volts + c * amps
        inputs.append((volts, amps))
    inputs.reverse()
    generator = volts + source_ohm * amps
    phase, delay = 0j, 0.0
    for (v, i), length, z, gamma, weight, index in zip(
        inputs,
        lengths_m,
        impedance_ohm,
        propagation_per_m,
        phase_per_volt_m,
        group_index,
        strict=True,
    ):
        walk = 1j * omega * index / C_M_PER_S
        forward, backward = (v + z * i) / 2, (v - z * i) / 2
        phase += (
            weight
            * np.exp(1j * omega * delay)
            * (forward * grown(walk - gamma, length) + backward * grown(walk + gamma, length))
        )
        delay += index * length / C_M_PER_S
    steady = load_ohm / (source_ohm + load_ohm) * float(np.sum(phase_per_volt_m * lengths_m))
    seen = volts / amps
    return {
        "modulation": abs(phase / generator) / steady,
        "reflection": abs((seen - source_ohm) / (seen + source_ohm)),
        "transmission": abs(2 * math.sqrt(source_ohm / load_ohm) / generator),
    }


def grown(rate: complex, length: float) -> complex:
    """∫ e^(rate z) dz over the section."""
    x = rate * length
    return length if abs(x) < 1e-9 else length * np.expm1(x) / x


def solve_station(job: tuple) -> dict:
    """Line constants and phase per volt of one cross-section."""
    pdk, line, width, options = job
    section = pdk["cross_sections"][line["cross_section"]] | {"width_um": width}
    pdk = pdk | {"cross_sections": {line["cross_section"]: section}}
    result = solve_modulator(pdk, line, with_metal=False, **options)
    loss = conductor_loss_np_per_m(
        result["vacuum_capacitance_f_per_m"],
        result["recessed_vacuum_capacitance_f_per_m"],
        result["recess_um"],
        result["impedance_ohm"],
        pdk["materials"][line["material"]]["resistivity_ohm_m"]["value"],
        1.0,
    )
    resistivity = pdk["materials"][line["material"]]["resistivity_ohm_m"]["value"]
    return {k: result[k] for k in LINE_KEYS[:3]} | {
        "root_hertz_loss": loss,
        "dc_resistance_ohm_per_m": dc_resistance_ohm_per_m(line, resistivity),
    }


def taper_stations(line: PushPullLine, count: int) -> list[dict]:
    """Drawn conductor and guide sizes at equal steps from the pad to the uniform line."""
    outlines = line.conductors()
    signal, ground = (np.split(outlines[k], 2) for k in ("signal", "upper_ground"))
    start = line.active_start - line.settings["pad_taper_um"]
    stations = []
    for x in np.linspace(start, line.active_start, count):
        half = float(np.interp(x, *signal[1][::-1].T))
        inner = float(np.interp(x, *ground[0].T))
        outer = float(np.interp(x, *ground[1][::-1].T))
        stations.append(
            {
                "x_um": float(x),
                "signal_width_um": 2 * half,
                "gap_um": inner - half,
                "ground_width_um": outer - inner,
                "guide_width_um": float(line.guide_widths(np.array([x]))[0]),
            }
        )
    return stations


def solve_taper(ir: EngineeringIR, line: PushPullLine, count: int, options: dict) -> list[dict]:
    pdk = ir.technology.model_dump(mode="json")
    electrodes = line.electrodes.model_dump(mode="json")
    sizes = taper_stations(line, count)
    names = ("signal_width_um", "gap_um", "ground_width_um")
    jobs = [
        (pdk, electrodes | {k: s[k] for k in names}, s["guide_width_um"], options) for s in sizes
    ]
    with ProcessPoolExecutor(WORKERS) as pool:
        return [s | r for s, r in zip(sizes, pool.map(solve_station, jobs), strict=True)]


class DrawnLine:
    """The electrodes of one push-pull line as sections from source to load."""

    def __init__(self, line: PushPullLine, stations: list[dict], slices: int = SLICES):
        x = np.array([s["x_um"] for s in stations])
        edges = np.linspace(x[0], x[-1], slices + 1)
        middle = (edges[1:] + edges[:-1]) / 2
        at = {k: np.exp(np.interp(middle, x, np.log([s[k] for s in stations]))) for k in LINE_KEYS}
        narrow, wide = line.access, line.guide
        share = (line.guide_widths(middle) - narrow.width_um) / (wide.width_um - narrow.width_um)
        index = narrow.mode.group_index + share * (wide.mode.group_index - narrow.mode.group_index)

        def whole(taper, pad, uniform) -> np.ndarray:
            side = np.concatenate([[pad], taper])
            return np.concatenate([side, [uniform], side[::-1]])

        self.lengths = 1e-6 * whole(
            np.diff(edges), line.settings["pad_straight_um"], line.active_length
        )
        first, last = stations[0], stations[-1]
        self.values = {k: whole(at[k], first[k], last[k]) for k in LINE_KEYS}
        self.group_index = whole(index, narrow.mode.group_index, wide.mode.group_index)
        self.uniform = len(self.lengths) // 2

    def at(self, frequency: float, *, only_uniform: bool = False, matched: bool = False, **ends):
        """Response with the resistance and internal inductance of the metal; where it is many
        skin depths thick this is `loaded_line`."""
        pick = slice(self.uniform, self.uniform + 1) if only_uniform else slice(None)
        z, n, vpi, loss, steady = (self.values[k][pick] for k in LINE_KEYS)
        omega = 2 * math.pi * frequency
        skin = 2 * loss * math.sqrt(frequency) * z
        resistance = np.hypot(skin, steady)
        series = resistance + 1j * (omega * z * n / C_M_PER_S + skin**2 / resistance)
        shunt = 1j * omega * n / (C_M_PER_S * z)
        z, gamma = np.sqrt(series / shunt), np.sqrt(series * shunt)
        if matched:
            ends = {"source_ohm": float(z[0].real), "load_ohm": float(z[-1].real)}
        return line_response(
            frequency, self.lengths[pick], z, gamma, 1 / vpi, self.group_index[pick], **ends
        )

    def sweep(self, frequencies=FREQUENCIES_HZ, **options) -> dict:
        rows = [self.at(float(f), **options) for f in frequencies]
        return {k: np.array([r[k] for r in rows]) for k in rows[0]}


def bandwidth_hz(frequencies: np.ndarray, modulation: np.ndarray) -> float | None:
    """First frequency 3 dB below the steady response, or None if it lies beyond the sweep."""
    decibels = 20 * np.log10(modulation)
    below = np.flatnonzero(decibels < -3)
    if not len(below) or below[0] == 0:
        return None
    i = below[0]
    return float(np.interp(3, -decibels[i - 1 : i + 1], frequencies[i - 1 : i + 1]))


def report(ir: EngineeringIR, *, count: int = STATIONS, slices: int = SLICES, **options) -> dict:
    instance = next(i for i in ir.netlist.instances if i.kind == "electro_optic_line")
    line = PushPullLine(ir, instance)
    stations = solve_taper(ir, line, count, options)
    drawn = DrawnLine(line, stations, slices)
    cases = {
        "uniform_line_matched": {"only_uniform": True, "matched": True},
        "uniform_line_50_ohm": {"only_uniform": True},
        "with_pads_50_ohm": {},
        "with_pads_45_ohm_load": {"load_ohm": 45.0},
        "with_pads_40_ohm_load": {"load_ohm": 40.0},
    }
    sweeps = {name: drawn.sweep(**case) for name, case in cases.items()}
    f = FREQUENCIES_HZ
    phase = drawn.lengths / drawn.values["single_arm_vpi_length_v_cm"]
    band = (f >= 1e9) & (f <= 67e9)
    return {
        "design": ir.specification.name,
        "electrodes": instance.voltage_control.electrodes,
        "length_um": instance.length_um,
        "stations": stations,
        "bandwidth_3db_ghz": {
            k: None if (b := bandwidth_hz(f, s["modulation"])) is None else b / 1e9
            for k, s in sweeps.items()
        },
        "highest_reflection_db_to_67_ghz": float(
            20 * np.log10(sweeps["with_pads_50_ohm"]["reflection"][band].max())
        ),
        "pad_and_taper_share_of_steady_phase": float(1 - phase[drawn.uniform] / phase.sum()),
        "frequency_ghz": (f / 1e9).tolist(),
        "modulation_db": {k: (20 * np.log10(s["modulation"])).tolist() for k, s in sweeps.items()},
        "reflection_db": (20 * np.log10(sweeps["with_pads_50_ohm"]["reflection"])).tolist(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path)
    parser.add_argument("--write", type=Path, help="JSON file for the full result")
    args = parser.parse_args()
    require("meow")
    ir = EngineeringIR.model_validate_json((args.run / "engineering_ir.json").read_text())
    result = report(ir)
    if args.write:
        args.write.write_text(json.dumps(result, indent=1) + "\n")
    hidden = ("frequency_ghz", "modulation_db", "reflection_db", "stations")
    print(json.dumps({k: v for k, v in result.items() if k not in hidden}, indent=2))


if __name__ == "__main__":
    main()
