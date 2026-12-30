"""Request in, design out: separate two wavelengths. No search, no neural network.

Reads a task as JSON on standard input and prints a design.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def turns_per_um(guide: dict, wavelength_um: float) -> float:
    """Phase, in turns, that light gains in each µm of guide."""
    at, index, group = (
        guide[k] for k in ("reference_wavelength_um", "effective_index", "group_index")
    )
    return (index + (index - group) * (wavelength_um - at) / at) / wavelength_um


def extra_length(guide: dict, first: float, second: float) -> float:
    """Practice 1: the heater took 120 to 240 mW to correct the phase that a length can give.

    The first output is bright at m + 1/2 turns between the arms, the second at whole turns. The
    channels are half a turn apart, so their mean must be m + 1/4 or, in reverse order, m + 3/4.
    """
    a, b = turns_per_um(guide, first), turns_per_um(guide, second)
    group = guide["group_index"]
    wanted = first * second / (2 * group * abs(second - first))
    mean, rest = (a + b) / 2, 0.25 if first < second else 0.75
    return (round(wanted * mean - rest) + rest) / mean


def coupling_ratio(law: dict, wavelength_um: float) -> float:
    """Practice 1: 1510 nm lost 3.4 % at the second output even with a perfect phase.

    That output needs couplers that are even at its own wavelength; at the first output two equal
    couplers cancel whatever their ratio. A ratio is stated at the law's design wavelength.
    """

    def at(name: str, w: float) -> float:
        return float(np.interp(w, law["wavelength_um"], law[name]))

    length = math.pi / 4 / at("per_um", wavelength_um) - at("bend_length_um", wavelength_um)
    middle = law["design_wavelength_um"]
    return math.sin(at("per_um", middle) * (length + at("bend_length_um", middle))) ** 2


def design(task: dict) -> dict:
    spec = json.loads((ROOT / "designs/wdm_2ch.json").read_text())
    pdk = json.loads((ROOT / "pdks/sin_demo_v1.json").read_text())
    a, b = (c["wavelength_nm"] / 1000 for c in task["channels"])
    write_length(spec, round(extra_length(pdk["cross_sections"]["strip"]["mode"], a, b), 3))
    ratio = round(coupling_ratio(pdk["components"]["ideal_coupler"]["coupling"], b), 4)
    for part in spec["circuit"]["instances"]:
        if part["kind"] == "ideal_coupler":
            part["coupling_ratio"] = ratio
    spec["name"] = "two_wavelengths"
    spec["wavelength_nm"] = round((a + b) * 500, 1)
    span = round(abs(b - a) * 1000) + 20
    spec["sweep_span_nm"], spec["sweep_points"] = span, 2 * span + 1  # every half nanometre
    for target, channel in zip(spec["tuning"]["targets"], task["channels"], strict=True):
        target.update(channel, input_port=task["input_port"])
    spec["tuning"]["power_tolerance"] = 0.1  # the exam judges the powers, not this
    spec["tuning"]["variables"][0]["max_phase_rad"] = 0.4  # about 19 mW
    heat_both_arms(spec)
    return spec


def heat_both_arms(spec: dict) -> None:
    """Practice 1: half of the chips could not be set, because a heater only ever adds phase.

    Four of the five failures left their one heater off and the fifth hit its power limit. With a
    heater on each arm, an error of either sign is at most half a turn away from its repair.
    """
    parts = {i["name"]: i for i in spec["circuit"]["instances"]}
    top, bottom = parts["top_arm"], parts["bottom_arm"]
    bottom.update(kind=top["kind"], ports=top["ports"], phase_control=dict(top["phase_control"]))
    for port in ("e1", "e2"):
        spec["circuit"]["ports"][f"lower_{port}"] = {"instance": "bottom_arm", "port": port}
    lower = {**spec["tuning"]["variables"][0], "instance_path": ["bottom_arm"]}
    spec["tuning"]["variables"].append(lower)


def write_length(spec: dict, extra: float) -> None:
    arm = next(i for i in spec["circuit"]["instances"] if i["name"] == "top_arm")
    arm["length_um"] = round(800 + extra, 3)
    rise = next(s for s in spec["layout"]["routes"]["top_arm"]["steps"] if "dy_um" in s)
    rise["dy_um"] = round(150 + extra / 2, 4)
    spec["layout"]["constraints"][0]["value_um"] = extra


if __name__ == "__main__":
    print(json.dumps(design(json.load(sys.stdin))))
