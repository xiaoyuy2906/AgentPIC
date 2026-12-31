"""Request in, design out: a ring that drops one wavelength. No search, no neural network.

Reads a task as JSON on standard input and prints a design.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SIDE_UM = 60  # how far the ring reaches beyond its couplers
PITCH_UM = 5  # between the two guides of a coupler's ports
SMALLEST_SPACING_NM = 1.05  # of the ring's own resonances; a longer ring only gets narrower


def turns_per_um(guide: dict, wavelength_um: float) -> float:
    at, index, group = (
        guide[k] for k in ("reference_wavelength_um", "effective_index", "group_index")
    )
    return (index + (index - group) * (wavelength_um - at) / at) / wavelength_um


def resonance_spacing(neighbour_nm: float) -> float:
    """Neighbours pass best halfway between two resonances. The longest ring that does so has
    room for heaters that stay cool."""
    order = math.floor(neighbour_nm / SMALLEST_SPACING_NM - 0.5)
    return neighbour_nm / (order + 0.5)


def coupling_ratio(spacing_nm: float, half_band_nm: float) -> float:
    """The ratio with the best worst case: the edge of the passband against the neighbours."""
    k = np.linspace(0.3, 0.8, 501)
    edge = math.sin(math.pi * half_band_nm / spacing_nm) ** 2
    dropped = k**2 / (k**2 + 4 * (1 - k) * edge)
    kept = 1 - (k / (2 - k)) ** 2
    return round(float(k[np.argmax(np.minimum(dropped, kept))]), 3)


def coupled_length(law: dict, ratio: float) -> float:
    middle = law["design_wavelength_um"]
    per_um, bends = (
        np.interp(middle, law["wavelength_um"], law[k]) for k in ("per_um", "bend_length_um")
    )
    return float(math.asin(math.sqrt(ratio)) / per_um - bends)


def design(task: dict) -> dict:
    spec = json.loads((ROOT / "designs/ring_target.json").read_text())
    pdk = json.loads((ROOT / "pdks/sin_demo_v1.json").read_text())
    guide = pdk["cross_sections"]["strip"]["mode"]
    law = pdk["components"]["ideal_coupler"]["coupling"]
    bend = pdk["rules"]["bend_radius_um"]
    wavelengths = [c["wavelength_nm"] for c in task["channels"]]
    middle, neighbour = wavelengths[0], wavelengths[4] - wavelengths[0]

    spacing = resonance_spacing(neighbour)
    ratio = coupling_ratio(spacing, wavelengths[2] - middle)
    turns = turns_per_um(guide, middle / 1000)
    wanted = (middle / 1000) ** 2 / (guide["group_index"] * spacing / 1000)
    around = round(wanted * turns) / turns  # a whole number of waves: resonant as drawn
    each = round(around / 2 - law["access_path_um"] - coupled_length(law, ratio), 3)
    height = each + PITCH_UM - 2 * SIDE_UM + (4 - math.pi) * bend

    parts = {i["name"]: i for i in spec["circuit"]["instances"]}
    right, left = parts["right_return"], parts["left_return"]
    parts["top_coupler"]["coupling_ratio"] = parts["bottom_coupler"]["coupling_ratio"] = ratio
    heater = {"phase_rad": 0, "active_length_um": math.floor(height - PITCH_UM - 2 * bend - 4)}
    right.update(length_um=each, phase_control=heater)
    left.update(kind=right["kind"], ports=right["ports"], length_um=each, phase_control=heater)
    for port in ("e1", "e2"):
        spec["circuit"]["ports"][f"left_{port}"] = {"instance": "left_return", "port": port}
    places = spec["layout"]["placements"]
    places["top_coupler"]["y_um"] = round(height, 4)
    places["bottom_coupler"]["y_um"] = round(PITCH_UM - height, 4)
    spec["layout"]["routes"]["right_return"]["steps"][0]["dx_um"] = SIDE_UM
    spec["layout"]["routes"]["left_return"]["steps"][0]["dx_um"] = -SIDE_UM

    spec.update(name="ring_filter", wavelength_nm=middle, tuning=None)
    spec["sweep_span_nm"], spec["sweep_points"] = 2 * neighbour, round(200 * neighbour) + 1
    return spec


if __name__ == "__main__":
    print(json.dumps(design(json.load(sys.stdin))))
