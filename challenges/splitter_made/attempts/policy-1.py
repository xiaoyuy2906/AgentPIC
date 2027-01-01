"""Request in, design out: split light in a stated ratio. Formulas only, no neural network.

The recipe of AGENTS.md: one coupler, whose ratio is the share that leaves at out1. Reads a task as
JSON on standard input and prints a design.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def design(task: dict) -> dict:
    spec = json.loads((ROOT / "designs/power_split.json").read_text())
    low, middle, high = (c["wavelength_nm"] for c in task["channels"])
    spec["circuit"]["instances"][0]["coupling_ratio"] = task["channels"][1]["power"]
    span = high - low + 10
    spec.update(name="splitter", wavelength_nm=middle, sweep_span_nm=span, sweep_points=span + 1)
    return spec


if __name__ == "__main__":
    print(json.dumps(design(json.load(sys.stdin))))
