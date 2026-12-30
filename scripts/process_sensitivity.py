"""How a guide and its side-by-side coupler change with width, thickness and core index.

    uv run --group em python scripts/process_sensitivity.py sin_demo_v1 strip

meow's local FDE solver, central differences. The coupling per µm follows from the two modes of a
pair of guides whose centres stay in place, so that wider guides leave a narrower gap.
"""

import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from agentpic.backends.electrostatics import graded_axis
from agentpic.materials import principal_indices

ROOT = Path(__file__).resolve().parent.parent
STEPS = {"width_nm": 20, "thickness_nm": 10, "core_index": 0.01}
GRID_UM = 0.03


def modes(job) -> list[float]:
    import meow as mw

    width, thickness, core, cladding, pitch, wavelength = job
    centres = [-pitch / 2, pitch / 2] if pitch else [0]
    faces = sorted({0.0, *(round(c + s * width / 2, 9) for c in centres for s in (-1, 1))})
    mesh = mw.Mesh2D(
        x=graded_axis(-3.5, 3.5, faces, GRID_UM, 1.04),
        y=graded_axis(-2, 2, [-thickness / 2, thickness / 2], GRID_UM, 1.04),
    )

    def box(material, order, x0, x1, y0, y1):
        shape = mw.Rectangle(x_min=x0, x_max=x1, y_min=y0, y_max=y1)
        return mw.Structure2D(material=material, geometry=shape, mesh_order=order)

    film = mw.IndexMaterial(name="core", n=core)
    structures = [box(mw.IndexMaterial(name="cladding", n=cladding), 10, -50, 50, -50, 50)]
    for c in centres:
        structures.append(box(film, 1, c - width / 2, c + width / 2, -thickness / 2, thickness / 2))
    cs = mw.CrossSection(structures=structures, mesh=mesh, env=mw.Environment(wl=wavelength))
    found = mw.compute_modes(cs, num_modes=6, post_process=lambda m: m)
    te = [m for m in found if np.sum(abs(m.Ex) ** 2) > 4 * np.sum(abs(m.Ey) ** 2)]
    return [float(np.real(m.neff)) for m in te[:2]]


def main(pdk_name: str, name: str) -> None:
    pdk = json.loads((ROOT / f"pdks/{pdk_name}.json").read_text())
    section = pdk["cross_sections"][name]
    gap = pdk["components"]["ideal_coupler"]["cell"]["settings"]["gap"]
    law = pdk["components"]["ideal_coupler"]["coupling"]
    middle, step = section["mode"]["reference_wavelength_um"], 0.05
    wavelengths = [middle - step, middle, middle + step]

    def index(material: str, wavelength: float) -> float:
        return principal_indices(pdk["materials"][material], wavelength)[0]

    changes = [{}] + [{k: s * v} for k, v in STEPS.items() for s in (-1, 1)]
    jobs = [
        (
            section["width_um"] + c.get("width_nm", 0) / 1000,
            section["thickness_um"] + c.get("thickness_nm", 0) / 1000,
            index(section["core_material"], w) + c.get("core_index", 0),
            index(section["cladding_material"], w),
            pitch,
            w,
        )
        for c in changes
        for pitch in (0, section["width_um"] + gap)
        for w in wavelengths
    ]
    with ProcessPoolExecutor(3) as pool:
        solved = iter(list(pool.map(modes, jobs)))
    points = []
    for _ in changes:
        n = [next(solved)[0] for _ in wavelengths]
        pairs = [next(solved) for _ in wavelengths]
        per_um = [math.pi * (a - b) / w for (a, b), w in zip(pairs, wavelengths, strict=True)]
        group = n[1] - middle * (n[2] - n[0]) / (2 * step)
        points.append({"effective_index": n[1], "group_index": group, "per_um": per_um[1]})
    nominal, *others = points
    per_unit = {
        k: {q: round((up[q] - down[q]) / (2 * v), 9) for q in nominal}
        for (k, v), down, up in zip(STEPS.items(), others[::2], others[1::2], strict=True)
    }
    record = {
        "solver": "meow FDE, central differences; a simulation, not a measurement",
        "grid_um": GRID_UM,
        "steps": STEPS,
        "nominal": {k: round(v, 5) for k, v in nominal.items()},
        "pdk": {
            "effective_index": section["mode"]["effective_index"],
            "group_index": section["mode"]["group_index"],
            "per_um": float(np.interp(middle, law["wavelength_um"], law["per_um"])),
        },
        "per_unit": per_unit,
    }
    path = ROOT / f"pdks/{pdk_name}.{name}.sensitivity.json"
    path.write_text(json.dumps(record, indent=1) + "\n")
    print(json.dumps(record, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
