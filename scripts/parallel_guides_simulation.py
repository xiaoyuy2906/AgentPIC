"""Simulate two guides that run side by side, for several lengths, in 3D with FDTDX.

    uv run --group em python scripts/parallel_guides_simulation.py sin_demo_v1 docs/data/sin_demo_v1_coupler.json 0.01 10 25 45

Lengths are those of the straight section in µm. The drawn cell is GDSFactory's `coupler`, bends
included. The core and cladding index are those at 1.55 µm for every wavelength.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

from agentpic.backends.planar_fdtd import mode_transmission, output_field

ROOT = Path(__file__).resolve().parent.parent
WAVELENGTHS_UM = [1.45, 1.5, 1.55, 1.6, 1.65]
REFERENCE_UM = 60
LAYERS = (6, 8)  # cells through the film
CELL = {"gap": 0.5, "dy": 5.0, "dx": 22.0}


def outlines(length: float, width: float, radius: float):
    """Merged polygons of the drawn cell, centred on x, with straight guides running outwards."""
    import gdsfactory as gf

    gf.gpdk.PDK.activate()
    section = gf.cross_section.strip(width=width, layer=(1, 0), radius=radius)
    cell = gf.components.coupler(length=length, cross_section=section, **CELL).dup()
    cell.flatten()
    ends = [port.center for port in cell.ports]
    left, right = min(x for x, _ in ends), max(x for x, _ in ends)
    middle, half = (left + right) / 2, (right - left) / 2
    axis = sum(y for _, y in ends) / len(ends)
    offset = max(y for _, y in ends) - axis
    shapes = [
        [(x - middle, y - axis) for x, y in polygon]
        for layer in cell.get_polygons_points().values()
        for polygon in layer
    ]
    for y in (-offset, offset):
        for x0, x1 in ((-500, -half + 0.01), (half - 0.01, 500)):
            low, high = y - width / 2, y + width / 2
            shapes.append([(x0, low), (x1, low), (x1, high), (x0, high)])
    return shapes, half, offset


def index(material: dict) -> float:
    return math.sqrt(
        1 + sum(t["b"] * 1.55**2 / (1.55**2 - t["c_um"] ** 2) for t in material["terms"])
    )


def fitted(runs: list[dict]) -> dict:
    """Share crossing over = sin²(per_um · (length + bend_length_um)), on the finest grid."""
    fine = [r for r in runs if r["layers"] == max(r["layers"] for r in runs)]
    lengths = np.array([r["length_um"] for r in fine])
    bar, cross = (np.array([r[k] for r in fine]) for k in ("bar", "cross"))
    share = cross / (bar + cross)
    fits = [
        least_squares(lambda p, y=y: np.sin(p[0] * (lengths + p[1])) ** 2 - y, [0.026, 9.0]).x
        for y in share.T
    ]
    return {
        "per_um": [round(float(k), 6) for k, _ in fits],
        "bend_length_um": [round(float(b), 3) for _, b in fits],
    }


def main(pdk_name: str, output: str, lengths: list[float]) -> None:
    pdk = json.loads((ROOT / f"pdks/{pdk_name}.json").read_text())
    section = pdk["cross_sections"]["strip"]
    width = section["width_um"]
    stack = {
        "core_index": index(pdk["materials"][section["core_material"]]),
        "cladding_index": index(pdk["materials"][section["cladding_material"]]),
        "thickness_um": section["thickness_um"],
    }
    drawn = {n: outlines(n, width, pdk["rules"]["bend_radius_um"]) for n in lengths}
    offset = drawn[lengths[0]][2]

    def field(count, shapes, length):
        return output_field(
            shapes,
            **stack,
            input_width_um=width,
            input_centre_um=-offset,
            region_um=(length, 8),
            wavelengths_um=WAVELENGTHS_UM,
            layers=count,
        )["field"]

    runs = []
    for count in LAYERS:
        low, high = -offset - width / 2, -offset + width / 2
        bar = field(count, [[(-500, low), (500, low), (500, high), (-500, high)]], REFERENCE_UM)
        cross = bar[:, :, ::-1].copy()  # the same guide on the other side of the axis
        cross[:, [1, 2]] *= -1
        for length, (shapes, half, _) in drawn.items():
            out = field(count, shapes, 2 * half)
            powers = [mode_transmission(out, guide) for guide in (bar, cross)]
            runs.append(
                {
                    "layers": count,
                    "length_um": length,
                    "bar": [round(float(p), 4) for p in powers[0]],
                    "cross": [round(float(p), 4) for p in powers[1]],
                    "loss_db": [round(-10 * math.log10(b + c), 3) for b, c in zip(*powers)],
                }
            )
            print("RESULT", json.dumps(runs[-1]), flush=True)
    record = {
        "solver": "FDTDX, 3D, through agentpic.backends.planar_fdtd",
        "pdk": pdk_name,
        "stack": stack,
        "cell": {"factory": "coupler", "settings": CELL},
        "wavelength_um": WAVELENGTHS_UM,
        "fit": fitted(runs),
        "runs": runs,
    }
    Path(output).write_text(json.dumps(record, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], [float(v) for v in sys.argv[3:]])
