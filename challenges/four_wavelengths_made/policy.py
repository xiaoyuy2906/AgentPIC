"""Request in, design out: separate four evenly spaced wavelengths. No neural network.

Three interferometers: the first parts odd from even channels, the other two part each pair. Reads
a task as JSON on standard input and prints a design.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ARM_UM = 800
APART_UM = 260  # how far the second stages lie above and below the first
NEXT_UM = 300  # from the first stage to the second ones


def turns_per_um(guide: dict, wavelength_um: float) -> float:
    """Phase, in turns, that light gains in each µm of guide."""
    at, index, group = (
        guide[k] for k in ("reference_wavelength_um", "effective_index", "group_index")
    )
    return (index + (index - group) * (wavelength_um - at) / at) / wavelength_um


def extra_length(guide: dict, first: list, second: list) -> float:
    """The first output is bright at m + 1/2 turns between the arms, the second at whole turns."""
    waves = sorted(first + second)
    step = waves[1] - waves[0]
    about = np.mean(waves) ** 2 / (2 * guide["group_index"] * step)
    lengths = np.arange(0.8 * about, 1.2 * about, 0.001)
    wanted = [(w, 0.5) for w in first] + [(w, 0.0) for w in second]
    off = [(lengths * turns_per_um(guide, w) - t + 0.5) % 1 - 0.5 for w, t in wanted]
    return round(float(lengths[np.argmin(np.abs(off).max(axis=0))]), 3)


def coupling_ratio(law: dict, wavelength_um: float) -> float:
    """Couplers that are even at this wavelength; a ratio is stated at the law's own."""

    def at(name: str, w: float) -> float:
        return float(np.interp(w, law["wavelength_um"], law[name]))

    length = math.pi / 4 / at("per_um", wavelength_um) - at("bend_length_um", wavelength_um)
    middle = law["design_wavelength_um"]
    return round(math.sin(at("per_um", middle) * (length + at("bend_length_um", middle))) ** 2, 4)


def add_stage(spec: dict, name: str, parts: dict, extra: float, ratio: float) -> None:
    """One interferometer with a heater on each arm: a heater only ever adds phase."""
    circuit, layout = spec["circuit"], spec["layout"]
    for part in ("splitter", "combiner"):
        circuit["instances"].append(
            parts[part] | {"name": f"{name}_{part}", "coupling_ratio": ratio}
        )
    for arm, longer, out, back, up in (
        ("top", extra, "o3", "o2", 1),
        ("bottom", 0, "o4", "o1", -1),
    ):
        guide = f"{name}_{arm}"
        circuit["instances"].append(
            parts["top_arm"] | {"name": guide, "length_um": round(ARM_UM + longer, 3)}
        )
        join(circuit, f"{name}_splitter", out, guide, "o1")
        join(circuit, guide, "o2", f"{name}_combiner", back)
        for port in ("e1", "e2"):
            circuit["ports"][f"{guide}_{port}"] = {"instance": guide, "port": port}
        rise = round(up * (150 + longer / 2), 4)
        layout["routes"][guide] = {
            "steps": [{"dx_um": 100}, {"dy_um": rise}, {"x_from_end_um": -100}]
        }
    layout["placements"][f"{name}_combiner"] = {
        "anchor": {"instance": f"{name}_splitter", "port": "o1"},
        "port": "o1",
        "x_um": 650,
    }
    layout["constraints"].append(
        {
            "kind": "length_difference",
            "a": f"{name}_top",
            "b": f"{name}_bottom",
            "value_um": extra,
        }
    )


def join(circuit: dict, a: str, from_port: str, b: str, to_port: str) -> None:
    ends = {"a": {"instance": a, "port": from_port}, "b": {"instance": b, "port": to_port}}
    circuit["connections"].append(ends)


def design(task: dict) -> dict:
    spec = json.loads((ROOT / "designs/wdm_2ch.json").read_text())
    pdk = json.loads((ROOT / "pdks/sin_demo_v1.json").read_text())
    guide = pdk["cross_sections"]["strip"]["mode"]
    law = pdk["components"]["ideal_coupler"]["coupling"]
    parts = {i["name"]: i for i in spec["circuit"]["instances"]}
    spec["circuit"] = {"instances": [], "connections": [], "ports": {}}
    spec["layout"] = {
        "placements": {"odd_even_splitter": {"x_um": 0, "y_um": 0}},
        "routes": {},
        "constraints": [],
    }
    circuit, layout = spec["circuit"], spec["layout"]
    waves = [c["wavelength_nm"] / 1000 for c in task["channels"]]
    outputs = [c["output_port"] for c in task["channels"]]
    stages = {
        "odd_even": (waves[0::2], waves[1::2]),
        "odd": (waves[0:1], waves[2:3]),
        "even": (waves[1:2], waves[3:4]),
    }
    for name, (first, second) in stages.items():
        ratio = coupling_ratio(law, float(np.mean(second)))
        add_stage(spec, name, parts, extra_length(guide, first, second), ratio)

    corner = (4 - math.pi) * pdk["rules"]["bend_radius_um"]
    for name, port, side in (("odd", "o4", -1), ("even", "o3", 1)):
        feed = f"to_{name}"
        length = round(NEXT_UM + APART_UM - corner, 3)
        circuit["instances"].append(parts["bottom_arm"] | {"name": feed, "length_um": length})
        join(circuit, "odd_even_combiner", port, feed, "o1")
        join(circuit, feed, "o2", f"{name}_splitter", "o1")
        layout["placements"][f"{name}_splitter"] = {
            "anchor": {"instance": "odd_even_combiner", "port": port},
            "port": "o1",
            "x_um": NEXT_UM,
            "y_um": side * APART_UM,
        }
        layout["routes"][feed] = {"steps": [{"dx_um": 100}, {"dy_um": side * APART_UM}]}

    circuit["ports"] |= {
        "in0": {"instance": "odd_even_splitter", "port": "o1"},
        "in1": {"instance": "odd_even_splitter", "port": "o2"},
        outputs[0]: {"instance": "odd_combiner", "port": "o4"},
        outputs[2]: {"instance": "odd_combiner", "port": "o3"},
        outputs[1]: {"instance": "even_combiner", "port": "o4"},
        outputs[3]: {"instance": "even_combiner", "port": "o3"},
        "unused_odd": {"instance": "odd_splitter", "port": "o2"},
        "unused_even": {"instance": "even_splitter", "port": "o2"},
    }
    # Practice 1: a point every half nanometre was too coarse for channels 5 and 8 nm apart. The
    # closer the channels, the narrower the peaks, so there are always 26 steps between channels.
    # Practice 2 refused all 60 designs: 25 steps gave an even number of points, without a middle.
    spacing = round(abs(waves[1] - waves[0]) * 1000, 3)
    spec.update(
        name="four_wavelengths",
        wavelength_nm=round((max(waves) + min(waves)) * 500, 1),
        sweep_span_nm=5 * spacing,
        sweep_points=5 * 26 + 1,
        port_order=["in0", "in1", "unused_odd", "unused_even", *outputs],
        tuning=None,
    )
    return spec


if __name__ == "__main__":
    print(json.dumps(design(json.load(sys.stdin))))
