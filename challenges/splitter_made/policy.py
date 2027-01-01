"""Request in, design out: split light in a stated ratio. Formulas only, no neural network.

Practice 1: one coupler passed 4 of 10. Its ratio drifts by about 2 % per 10 nm, fabrication moves
it as well, and nothing on the chip can correct it. This version is a short interferometer between
two even couplers. The share depends on the phase between its arms, which hardly changes with
wavelength, and heaters can correct it. Reads a task as JSON on standard input, prints a design.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RISE_UM = 110  # just more than the two bends; short arms collect less error
HEATER_UM = 120
STEP_UM = 50  # one bend before the arms rise


def at(law: dict, name: str, wavelength_um: float) -> float:
    return float(np.interp(wavelength_um, law["wavelength_um"], law[name]))


def even_length(law: dict, wavelength_um: float) -> float:
    """Coupled length that splits this wavelength evenly."""
    quarter = math.pi / 4 / at(law, "per_um", wavelength_um)
    return quarter - at(law, "bend_length_um", wavelength_um)


def share(law: dict, length: float, wavelength_um: float) -> float:
    angle = at(law, "per_um", wavelength_um) * (length + at(law, "bend_length_um", wavelength_um))
    return math.sin(angle) ** 2


def extra_length(guide: dict, wanted: float, best: float, wavelength_um: float) -> float:
    """Arms that differ by this much send the wanted share to out1, of `best` at equal arms."""
    turns = math.acos(math.sqrt(min(1, wanted / best))) / math.pi
    reference = guide["reference_wavelength_um"]
    index = guide["effective_index"] + (guide["effective_index"] - guide["group_index"]) * (
        wavelength_um / reference - 1
    )
    return turns * wavelength_um / index


def design(task: dict) -> dict:
    spec = json.loads((ROOT / "designs/wdm_2ch.json").read_text())
    pdk = json.loads((ROOT / "pdks/sin_demo_v1.json").read_text())
    law, bend = pdk["components"]["ideal_coupler"]["coupling"], pdk["rules"]["bend_radius_um"]
    waves = [c["wavelength_nm"] / 1000 for c in task["channels"]]
    coupled = even_length(law, waves[1])
    best = np.mean([4 * s * (1 - s) for s in (share(law, coupled, w) for w in waves)])
    guide = pdk["cross_sections"]["strip"]["mode"]
    extra = round(extra_length(guide, task["channels"][1]["power"], best, waves[1]), 3)

    across = 2 * STEP_UM + 2 * bend + HEATER_UM + 10
    arm = across + 2 * RISE_UM - 2 * (4 - math.pi) * bend
    parts = {i["name"]: i for i in spec["circuit"]["instances"]}
    ratio = round(share(law, coupled, law["design_wavelength_um"]), 4)
    parts["splitter"]["coupling_ratio"] = parts["combiner"]["coupling_ratio"] = ratio
    heater = {"phase_rad": 0, "active_length_um": HEATER_UM}
    for name, longer, up in (("top_arm", extra, 1), ("bottom_arm", 0, -1)):
        parts[name].update(
            kind="phase_shifter",
            ports=parts["top_arm"]["ports"],
            length_um=round(arm + longer, 3),
            phase_control=heater,
        )
        spec["layout"]["routes"][name]["steps"] = [
            {"dx_um": STEP_UM},
            {"dy_um": round(up * (RISE_UM + longer / 2), 4)},
            {"x_from_end_um": -STEP_UM},
        ]
    for port in ("e1", "e2"):
        spec["circuit"]["ports"][f"lower_{port}"] = {"instance": "bottom_arm", "port": port}
    length = round(across + law["access_path_um"] + coupled, 3)
    spec["layout"]["placements"]["combiner"]["x_um"] = length
    spec["layout"]["constraints"][0]["value_um"] = extra
    span = round(1000 * (waves[2] - waves[0])) + 10
    spec.update(name="splitter", tuning=None, wavelength_nm=task["channels"][1]["wavelength_nm"])
    spec.update(sweep_span_nm=span, sweep_points=span + 1)
    return spec


if __name__ == "__main__":
    print(json.dumps(design(json.load(sys.stdin))))
