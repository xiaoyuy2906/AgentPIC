"""Sidewall angle, etch depth and ridge width sensitivity of cpw_15_4 on the rwg2500 rib.

uv run --group em python scripts/rib_sweep.py
"""

import copy
import csv
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from agentpic.characterize_modulator import frequency_figures, group_index
from agentpic.electro_optic import solve_modulator

P = json.load(open("pdks/lnoi400.json"))
LINE = P["electrodes"]["cpw_15_4"]
NOMINAL = 0.2 / math.tan(math.radians(77))


def run(case):
    label, change, grids = case
    pdk = copy.deepcopy(P)
    s = pdk["cross_sections"]["rwg2500"]
    s.update(change)
    r = solve_modulator(pdk, LINE, optical_grid_um=grids[0], static_grid_um=grids[1])
    ng = group_index(pdk, s, grids[0])
    f = frequency_figures(r, 0.01, pdk["materials"]["gold"]["resistivity_ohm_m"]["value"], ng)
    depth = s["thickness_um"] - s["slab_thickness_um"]
    slope = depth / math.tan(math.radians(s["sidewall_angle_deg"]))
    top = s["width_um"] - (slope if s["drawn_width_at"] == "mid_height" else 0)
    return dict(
        sweep=label,
        angle_deg=s["sidewall_angle_deg"],
        etch_um=round(depth, 4),
        top_um=round(top, 4),
        bottom_um=round(top + 2 * slope, 4),
        optical_grid_um=grids[0],
        neff=r["effective_index"],
        ng=ng,
        vpi_l_push_pull=r["single_arm_vpi_length_v_cm"] / 2,
        vpi_10mm=r["single_arm_vpi_length_v_cm"] / 2,
        metal_loss_db_cm=r["metal_loss_db_per_cm"],
        z50_ohm=f["at_50_ghz"]["impedance_ohm"],
        nm50=f["at_50_ghz"]["microwave_index"],
        bw_10mm_ghz=f["bandwidth_3db_hz"] / 1e9,
    )


N, F = (0.025, 0.02), (0.0175, 0.01)
cases = [
    ("angle_top_fixed", {"sidewall_angle_deg": a}, N) for a in (60, 65, 70, 75, 77, 80, 85, 90)
]
cases += [
    (
        "angle_mid_fixed",
        {"sidewall_angle_deg": a, "drawn_width_at": "mid_height", "width_um": 2.5 + NOMINAL},
        N,
    )
    for a in (60, 70, 77, 80, 90)
]
cases += [
    ("etch_depth", {"slab_thickness_um": round(0.4 - d, 4)}, N) for d in (0.18, 0.19, 0.21, 0.22)
]
cases += [("top_width", {"width_um": w}, N) for w in (2.3, 2.4, 2.6, 2.7)]
cases += [("fine_mesh", {"sidewall_angle_deg": a}, F) for a in (60, 77, 90)]
if __name__ == "__main__":
    with ProcessPoolExecutor(7) as pool:
        rows = list(pool.map(run, cases))
    out = Path("docs/data/lnoi400-rib-sweep.csv")
    with out.open("w", newline="") as h:
        w = csv.DictWriter(h, rows[0])
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(
            *(
                f"{v:.5g}"
                if k not in ("neff", "ng", "vpi_l_push_pull") and isinstance(v, float)
                else f"{v:.5f}"
                if isinstance(v, float)
                else v
                for k, v in r.items()
            )
        )
