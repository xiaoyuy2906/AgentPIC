"""Request in, design out: a modulator below a voltage. No search, no neural network.

Reads a task as JSON on standard input and prints a design.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VPI_LENGTH_V_CM = 3.17  # cpw_15_5p85
MARGIN = 1.12  # a made device is expected to need this much more voltage


def design(task: dict) -> dict:
    spec = json.loads((ROOT / "designs/mzm_ltoi_100g.json").read_text())
    voltage = task["maximum_half_wave_voltage_v"] / MARGIN
    line = next(i for i in spec["circuit"]["instances"] if i["kind"] == "electro_optic_line")
    line["length_um"] = round(VPI_LENGTH_V_CM / voltage * 1e4)
    line["voltage_control"]["voltage_v"] = round(voltage, 4)
    return spec | {"name": "modulator_made"}


if __name__ == "__main__":
    print(json.dumps(design(json.load(sys.stdin))))
