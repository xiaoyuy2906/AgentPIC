"""Request in, design out: a ring that drops one wavelength. Formulas only, no neural network.

Reads a task as JSON on standard input and prints a design.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SIDE_UM = 50  # how far the ring reaches beyond its couplers: one bend
PITCH_UM = 5  # between the two guides of a coupler's ports
HOTTEST_K = 300  # what the request allows a heater
CHIPS = 400  # imagined chips on which a ring is judged


def turns_per_um(guide: dict, wavelength_um: float) -> float:
    at, index, group = (
        guide[k] for k in ("reference_wavelength_um", "effective_index", "group_index")
    )
    return (index + (index - group) * (wavelength_um - at) / at) / wavelength_um


def heater_length(ring_um: float, coupler_um: float, bend: float) -> float:
    """Straight guide on one side of the ring."""
    height = ring_um / 2 - coupler_um + PITCH_UM - 2 * SIDE_UM + (4 - math.pi) * bend
    return math.floor(height - PITCH_UM - 2 * bend)


def reach(ring_um: float, pdk: dict) -> float:
    """Turns by which two heaters, one on each side, can shift the light at their hottest."""
    heating, law = (
        pdk["components"]["phase_shifter"]["heating"],
        pdk["components"]["ideal_coupler"]["coupling"],
    )
    coupler = law["access_path_um"] + coupled_length(law, 0.52)
    length = max(0, heater_length(ring_um, coupler, pdk["rules"]["bend_radius_um"]))
    watts = 2 * length * 1e-6 * HOTTEST_K / heating["heater_rise_k_per_w_per_m"]
    return watts * 1000 / (2 * heating["half_wave_power_mw"])


def ring_and_share(middle: float, neighbour: float, half_band: float, pdk: dict) -> tuple:
    """The ring length and coupler share that work on most chips.

    Practice 2 passed 9 of 10, but 100 more chips only 75 %. A short ring has a wide passband and
    no room for heaters that shift it a whole turn; a long one the reverse. The best compromise
    depends on the task, so weigh it with closed formulas on chips that are off as stated. The
    neighbours need not lie exactly halfway between two peaks: close to it is as good.
    """
    errors = json.loads((ROOT / "challenges/ring_filter_made/challenge.json").read_text())
    slope = json.loads((ROOT / "pdks/sin_demo_v1.strip.sensitivity.json").read_text())["per_unit"]
    law = pdk["components"]["ideal_coupler"]["coupling"]
    group = pdk["cross_sections"]["strip"]["mode"]["group_index"]
    draw = np.random.default_rng(0)
    off = {k: errors["fabrication"][k] * draw.normal(size=CHIPS) for k in slope}
    group = group + sum(off[k] * slope[k]["group_index"] for k in slope)
    stronger = sum(off[k] * slope[k]["per_um"] for k in slope) / at(law, "per_um", middle / 1000)
    needed = (np.arange(CHIPS) + 0.5) / CHIPS  # turns to the next peak: anything is as likely
    draw.shuffle(needed)
    aside = np.linspace(-0.06, 0.06, 13)[:, None]  # setting the peak a little off the middle
    offsets = np.array([-half_band, half_band, -neighbour, neighbour])
    waves = 1000 / (middle + offsets) - 1000 / middle

    # Of 200 chips, eight fell just short; in seven the couplers were 3 to 5 % too strong, so the
    # share had been set too high. A coupler takes more light at longer wavelengths: every
    # wavelength now has its own share, chosen in steps of 0.0025 instead of 0.01.
    length = coupled_length(law, 0.52, middle / 1000)
    angles = np.array([angle(law, length, (middle + o) / 1000) for o in offsets])
    steeper = (angles / angle(law, length, middle / 1000))[:, None, None]
    shares = np.linspace(0.45, 0.55, 41)[:, None, None, None]
    share = np.sin(np.arcsin(np.sqrt(shares)) * steeper * (1 + stronger)) ** 2
    best = (-1.0, 0.0, 0.0)
    for ring in np.arange(760, 1300, 4):
        x = ring * group * waves[:, None, None] + aside
        peak = share**2 / (share**2 + 4 * (1 - share) * np.sin(np.pi * x) ** 2)
        worst = np.minimum(peak[:, :2].min(axis=1), 1 - peak[:, 2:].max(axis=1))
        possible = (needed + aside) % 1 <= reach(ring, pdk)
        margin = np.where(possible, worst, 0).max(axis=1) - errors["minimum_power"]
        # Count the chips that pass, and among equals prefer more to spare.
        score = np.mean(1 / (1 + np.exp(-np.clip(margin / 0.003, -50, 50))), axis=1)
        i = int(np.argmax(score))
        best = max(best, (float(score[i]), float(ring), float(shares[i, 0, 0, 0])))
    return best[1:]


def at(law: dict, name: str, wavelength_um: float) -> float:
    return float(np.interp(wavelength_um, law["wavelength_um"], law[name]))


def angle(law: dict, length: float, wavelength_um: float) -> float:
    return at(law, "per_um", wavelength_um) * (length + at(law, "bend_length_um", wavelength_um))


def coupled_length(law: dict, share: float, wavelength_um: float = 1.55) -> float:
    full = math.asin(math.sqrt(share)) / at(law, "per_um", wavelength_um)
    return full - at(law, "bend_length_um", wavelength_um)


def stated_ratio(law: dict, share: float, wavelength_um: float) -> float:
    """Practice 1: at 1530 nm the couplers were too weak and at 1570 nm too strong.

    A ratio is stated at the law's design wavelength; the share is wanted at the channel's own.
    """
    length = coupled_length(law, share, wavelength_um)
    return round(math.sin(angle(law, length, law["design_wavelength_um"])) ** 2, 4)


def design(task: dict) -> dict:
    spec = json.loads((ROOT / "designs/ring_target.json").read_text())
    pdk = json.loads((ROOT / "pdks/sin_demo_v1.json").read_text())
    guide = pdk["cross_sections"]["strip"]["mode"]
    law = pdk["components"]["ideal_coupler"]["coupling"]
    bend = pdk["rules"]["bend_radius_um"]
    wavelengths = [c["wavelength_nm"] for c in task["channels"]]
    middle, neighbour = wavelengths[0], wavelengths[4] - wavelengths[0]

    wanted, share = ring_and_share(middle, neighbour, wavelengths[2] - middle, pdk)
    ratio = stated_ratio(law, share, middle / 1000)
    turns = turns_per_um(guide, middle / 1000)
    around = round(wanted * turns) / turns  # a whole number of waves: resonant as drawn
    each = round(around / 2 - law["access_path_um"] - coupled_length(law, ratio), 3)
    height = each + PITCH_UM - 2 * SIDE_UM + (4 - math.pi) * bend

    parts = {i["name"]: i for i in spec["circuit"]["instances"]}
    right, left = parts["right_return"], parts["left_return"]
    parts["top_coupler"]["coupling_ratio"] = parts["bottom_coupler"]["coupling_ratio"] = ratio
    heater = {"phase_rad": 0, "active_length_um": math.floor(height - PITCH_UM - 2 * bend)}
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
