"""Request in, design out: a ring that drops one wavelength. No search, no neural network.

Reads a task as JSON on standard input and prints a design.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SIDE_UM = 52  # how far the ring reaches beyond its couplers
PITCH_UM = 5  # between the two guides of a coupler's ports
HOTTEST_K = 300  # what the request allows a heater
REACH = 0.96  # of a full turn; the passband forgives the rest


def turns_per_um(guide: dict, wavelength_um: float) -> float:
    at, index, group = (
        guide[k] for k in ("reference_wavelength_um", "effective_index", "group_index")
    )
    return (index + (index - group) * (wavelength_um - at) / at) / wavelength_um


def heater_length(ring_um: float, coupler_um: float, bend: float) -> float:
    """Straight guide on one side of the ring, less a small margin at its ends."""
    height = ring_um / 2 - coupler_um + PITCH_UM - 2 * SIDE_UM + (4 - math.pi) * bend
    return math.floor(height - PITCH_UM - 2 * bend - 4)


def resonance_spacing(neighbour_nm: float, middle_nm: float, pdk: dict) -> float:
    """Neighbours pass best halfway between two resonances of the ring.

    Practice 1: the longest such ring failed. Its peaks were barely wide enough, and over seven of
    them the changing spacing added up. So take the shortest ring whose heaters, one on each side,
    can still shift it by a whole turn, because nobody knows where its peaks will be.
    """
    heating = pdk["components"]["phase_shifter"]["heating"]
    index = pdk["cross_sections"]["strip"]["mode"]["group_index"]
    law, bend = pdk["components"]["ideal_coupler"]["coupling"], pdk["rules"]["bend_radius_um"]
    coupler = law["access_path_um"] + coupled_length(law, 0.55)
    for order in range(100):
        spacing = neighbour_nm / (order + 0.5)
        ring = middle_nm**2 / (index * spacing) / 1000
        length = heater_length(ring, coupler, bend)
        if length <= 0:
            continue
        watts_per_m = HOTTEST_K / heating["heater_rise_k_per_w_per_m"]
        turns = 2 * length * watts_per_m / 1000 / (2 * heating["half_wave_power_mw"])
        if turns >= REACH:
            return spacing
    raise ValueError("no ring has room for its heaters")


def best_share(spacing_nm: float, half_band_nm: float) -> float:
    """The share with the best worst case: the edge of the passband against the neighbours."""
    k = np.linspace(0.3, 0.8, 501)
    edge = math.sin(math.pi * half_band_nm / spacing_nm) ** 2
    dropped = k**2 / (k**2 + 4 * (1 - k) * edge)
    kept = 1 - (k / (2 - k)) ** 2
    return float(k[np.argmax(np.minimum(dropped, kept))])


def at(law: dict, name: str, wavelength_um: float) -> float:
    return float(np.interp(wavelength_um, law["wavelength_um"], law[name]))


def coupled_length(law: dict, share: float, wavelength_um: float = 1.55) -> float:
    angle = math.asin(math.sqrt(share))
    return angle / at(law, "per_um", wavelength_um) - at(law, "bend_length_um", wavelength_um)


def stated_ratio(law: dict, share: float, wavelength_um: float) -> float:
    """Practice 1: at 1530 nm the couplers were too weak and at 1570 nm too strong.

    A ratio is stated at the law's design wavelength; the share is wanted at the channel's own.
    """
    length, middle = coupled_length(law, share, wavelength_um), law["design_wavelength_um"]
    angle = at(law, "per_um", middle) * (length + at(law, "bend_length_um", middle))
    return round(math.sin(angle) ** 2, 4)


def design(task: dict) -> dict:
    spec = json.loads((ROOT / "designs/ring_target.json").read_text())
    pdk = json.loads((ROOT / "pdks/sin_demo_v1.json").read_text())
    guide = pdk["cross_sections"]["strip"]["mode"]
    law = pdk["components"]["ideal_coupler"]["coupling"]
    bend = pdk["rules"]["bend_radius_um"]
    wavelengths = [c["wavelength_nm"] for c in task["channels"]]
    middle, neighbour = wavelengths[0], wavelengths[4] - wavelengths[0]

    spacing = resonance_spacing(neighbour, middle, pdk)
    ratio = stated_ratio(law, best_share(spacing, wavelengths[2] - middle), middle / 1000)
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
