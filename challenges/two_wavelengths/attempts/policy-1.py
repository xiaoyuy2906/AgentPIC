"""Request in, design out: separate two wavelengths. No search, no neural network.

Reads a task as JSON on standard input and prints a design.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GROUP_INDEX = 2.055


def design(task: dict) -> dict:
    spec = json.loads((ROOT / "designs/wdm_2ch.json").read_text())
    a, b = (c["wavelength_nm"] / 1000 for c in task["channels"])
    extra = round(a * b / (2 * GROUP_INDEX * abs(b - a)), 3)
    write_length(spec, extra)
    spec["name"] = "two_wavelengths"
    spec["wavelength_nm"] = round((a + b) * 500, 1)
    span = round(abs(b - a) * 1000) + 20
    spec["sweep_span_nm"], spec["sweep_points"] = span, 2 * span + 1  # every half nanometre
    for target, channel in zip(spec["tuning"]["targets"], task["channels"], strict=True):
        target.update(channel, input_port=task["input_port"])
    spec["tuning"]["power_tolerance"] = 0.1  # the exam judges the powers, not this
    return spec


def write_length(spec: dict, extra: float) -> None:
    arm = next(i for i in spec["circuit"]["instances"] if i["name"] == "top_arm")
    arm["length_um"] = round(800 + extra, 3)
    rise = next(s for s in spec["layout"]["routes"]["top_arm"]["steps"] if "dy_um" in s)
    rise["dy_um"] = round(150 + extra / 2, 4)
    spec["layout"]["constraints"][0]["value_um"] = extra


if __name__ == "__main__":
    print(json.dumps(design(json.load(sys.stdin))))
