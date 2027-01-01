"""Simulate the PDK's 2x2 multimode coupler in 3D with FDTDX and save its splitting.

    uv run --group em python scripts/coupler_simulation.py ltoi300 docs/data/ltoi300_2x2.json 67.5 69.5

Lengths are those of the multimode section in µm. Each takes about half an hour per grid.

    ... coupler_simulation.py lnoi400 docs/data/lnoi400_2x2.json 76.5 --layers 10 11

`--layers` sets the cells across the film and gives the crystal one index per direction. At 10 and
11 layers a length takes 1.5 to several hours and most of 32 GB.
"""

import json
import math
import sys
from pathlib import Path

import fdtdx
import jax.numpy as jnp
import numpy as np

from agentpic.backends.planar_fdtd import mode_transmission, output_field

ROOT = Path(__file__).resolve().parent.parent
WAVELENGTHS_UM = [1.53, 1.55, 1.57]
REFERENCE_UM = 60  # a shorter bare guide still carries light the source radiated
CELLS_UM = (0.06, 0.05)  # near these, a whole number of cells spans the film


def rectangle(x0, x1, centre, width):
    low, high = centre - width / 2, centre + width / 2
    return [(x0, low), (x1, low), (x1, high), (x0, high)]


def coupler(length, cell, width, offset):
    half, taper = length / 2, cell["length_taper"]
    outlines = [rectangle(-half, half, 0, cell["width_mmi"])]
    for y in (-offset, offset):
        for side in (-1, 1):
            near, far = side * half, side * (half + taper)
            outlines.append(rectangle(*sorted((far, side * 500)), y, width))
            wide, narrow = cell["width_taper"] / 2, width / 2
            outlines.append(
                [(far, y - narrow), (near, y - wide), (near, y + wide), (far, y + narrow)]
            )
    return outlines


def index_at_1550(terms: list) -> float:
    return math.sqrt(1 + sum(t["b"] * 1.55**2 / (1.55**2 - t["c_um"] ** 2) for t in terms))


def one_index_per_direction(indices: tuple) -> None:
    """Assemble the same objects once per direction and keep that direction's permittivity."""
    place = fdtdx.place_objects

    def assemble(object_list, **options):
        kept = []
        for axis, index in enumerate(indices):
            film = fdtdx.Material(permittivity=index**2)
            objects = [
                o.aset("materials", {**o.materials, "core": film}) if o.name == "layer" else o
                for o in object_list
            ]
            result = place(object_list=objects, **options)
            kept.append(result[1].inv_permittivities[axis])
        arrays = result[1].aset("inv_permittivities", jnp.stack(kept))
        return (result[0], arrays, *result[2:])

    fdtdx.place_objects = assemble


def main(pdk_name: str, output: str, lengths: list[float], layers=None, saved=None) -> None:
    """`saved` maps (layers, length or "reference") to fields already simulated."""
    pdk = json.loads((ROOT / f"pdks/{pdk_name}.json").read_text())
    component = pdk["components"]["ideal_coupler"]
    cell = component["cell"]["settings"]
    section = pdk["cross_sections"][component["cell"]["cross_section"]]
    # Film and guides lie so that the light's field, along y, is along the optic axis.
    film = pdk["materials"][section["core_material"]]
    index = index_at_1550(film["extraordinary_terms"])
    stack = {
        "core_index": index,
        "cladding_index": 1.444,
        "thickness_um": section["thickness_um"],
        "slab_thickness_um": section["slab_thickness_um"],
        "sidewall_angle_deg": section["sidewall_angle_deg"],
    }
    by_direction = {}
    if layers:
        ordinary = index_at_1550(film["ordinary_terms"])
        one_index_per_direction((ordinary, index, ordinary))
        by_direction = {"core_index_by_direction": [ordinary, index, ordinary]}
    layers = layers or [round(section["thickness_um"] / cell_um) for cell_um in CELLS_UM]
    offset = component["ports"][1]["position_um"][1]
    width = section["width_um"]

    def field(count, key, outlines, length):
        if saved is not None:
            return np.load(saved[count, key])
        return output_field(
            outlines,
            **stack,
            input_width_um=width,
            input_centre_um=-offset,
            region_um=(length, 9),
            wavelengths_um=WAVELENGTHS_UM,
            layers=count,
        )["field"]

    runs = []
    for count in layers:
        bare = [rectangle(-500, 500, -offset, width)]
        bar = field(count, "reference", bare, REFERENCE_UM)
        cross = bar[:, :, ::-1].copy()  # the same guide on the other side of the axis
        cross[:, [1, 2]] *= -1
        for length in lengths:
            shape = coupler(length, cell, width, offset)
            out = field(count, length, shape, length + 2 * cell["length_taper"])
            powers = [mode_transmission(out, guide) for guide in (bar, cross)]
            runs.append(
                {
                    "layers": count,
                    "settings": {**cell, "length_mmi": length},
                    "bar": [round(float(p), 4) for p in powers[0]],
                    "cross": [round(float(p), 4) for p in powers[1]],
                    "loss_db": [round(-10 * math.log10(b + c), 3) for b, c in zip(*powers)],
                }
            )
            print(runs[-1], flush=True)
    record = {
        "solver": "FDTDX, 3D, through agentpic.backends.planar_fdtd",
        "pdk": pdk_name,
        "stack": stack | by_direction,
        "wavelength_um": WAVELENGTHS_UM,
        "runs": runs,
    }
    Path(output).write_text(json.dumps(record, indent=1) + "\n")


if __name__ == "__main__":
    numbers, _, counts = " ".join(sys.argv[3:]).partition("--layers")
    main(*sys.argv[1:3], [float(v) for v in numbers.split()], [int(v) for v in counts.split()])
