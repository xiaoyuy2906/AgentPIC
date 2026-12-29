"""Score a planar shape: what is made of it, and how much light it loses in 3D.

Searches call this module and never change it. `fingerprint` names the exact scorer, so a result
found with another one is recognised as out of date instead of being compared with new ones.
"""

from __future__ import annotations

import hashlib
import json
import math
from importlib.metadata import version
from pathlib import Path

import numpy as np

SEARCH_LAYERS = 6
FINAL_LAYERS = 8
FILL_MARGIN_NM = 15
SCORER = ("evaluate_shape.py", "backends/planar_fdtd.py", "backends/fdtd.py")
SEARCH_ONLY = ("parameters", "start", "max_evaluations", "maximum_loss_db", "strips", "name")


def fingerprint(goal: dict) -> str:
    """Hash of the scoring code, its solver version and the part of the goal that is scored."""
    package = Path(__file__).parent
    digest = hashlib.sha256()
    for name in SCORER:
        digest.update((package / name).read_bytes())
    scored = {k: v for k, v in goal.items() if k not in SEARCH_ONLY}
    digest.update(json.dumps([version("fdtdx"), scored], sort_keys=True).encode())
    return digest.hexdigest()[:16]


def outline(strip: dict, spacing_um: float = 0.02) -> list[tuple[float, float]]:
    """Polygon of a strip; monotone cubic edges stay between the values at the stations."""
    from scipy.interpolate import PchipInterpolator

    at, centre, width = (
        np.array([s[k] for s in strip["stations"]]) for k in ("at_um", "centre_um", "width_um")
    )
    if strip["mirrored"]:
        at = np.concatenate([-at[:0:-1], at])
        centre, width = (np.concatenate([v[:0:-1], v]) for v in (centre, width))
    s = np.linspace(at[0], at[-1], math.ceil((at[-1] - at[0]) / spacing_um) + 1)
    middle, half = PchipInterpolator(at, centre)(s), PchipInterpolator(at, width)(s) / 2
    along = [*zip(s, middle - half, strict=True)]
    points = along + [*zip(s[::-1], (middle + half)[::-1], strict=True)]
    return [(b, a) if strip["axis"] == "y" else (a, b) for a, b in points]


def guide(port, region_um, far_um: float = 100.0) -> list[tuple[float, float]]:
    """Straight guide from the edge of the region outwards."""
    low, high = port["centre_um"] - port["width_um"] / 2, port["centre_um"] + port["width_um"] / 2
    along_x = port["side"] in ("west", "east")
    sign = 1 if port["side"] in ("east", "north") else -1
    near, far = sign * region_um[0 if along_x else 1] / 2, sign * far_um
    corners = [(near, low), (far, low), (far, high), (near, high)]
    return corners if along_x else [(b, a) for a, b in corners]


def makeable(outlines: list, minimum_um: float) -> tuple[list, list[str]]:
    """The union of polygons with every gap below the minimum feature filled, and what is wrong.

    Strips that flare where they cross leave slivers no process can etch. A search finds them,
    because they help on paper, so the filled shape is the one that is simulated.
    """
    import klayout.db as kdb

    def disk(radius: float, corners: int = 32) -> kdb.Polygon:
        turn = [2 * math.pi * (i + 0.5) / corners for i in range(corners)]
        radius /= math.cos(math.pi / corners)
        return kdb.Polygon(
            [kdb.Point(round(radius * math.cos(t)), round(radius * math.sin(t))) for t in turn]
        )

    minimum = round(minimum_um * 1000)
    region = kdb.Region()
    for points in outlines:
        region.insert(kdb.Polygon([kdb.Point(round(x * 1e3), round(y * 1e3)) for x, y in points]))
    region.merge()
    tool = disk(minimum / 2 + FILL_MARGIN_NM)
    grown = region.minkowski_sum(tool).merged()
    # Shrinking is growing the outside.
    outside = (kdb.Region(grown.bbox().enlarged(1000, 1000)) - grown).minkowski_sum(tool)
    filled = (kdb.Region(grown.bbox()) - outside.merged()).merged().smoothed(1).merged()
    problems = []
    # The facets of one filled corner are not a gap; with this radius those below 60° pass.
    if filled.space_check(minimum, ignore_angle=60).count():
        problems.append("a gap is narrower than the minimum feature")
    if filled.width_check(minimum, ignore_angle=60).count():
        problems.append("the drawn shape is narrower than the minimum feature")
    polygons = [
        [(p.x / 1000, p.y / 1000) for p in polygon.to_simple_polygon().each_point()]
        for polygon in filled.each()
    ]
    return polygons, problems


def drawn(goal: dict, strips: list[dict]) -> tuple[list, list[str]]:
    """Strips and guides as one makeable shape."""
    ports = [guide(p, goal["region_um"]) for p in (goal["input"], *goal["outputs"])]
    return makeable([outline(s) for s in strips] + ports, goal["minimum_feature_um"])


class Simulator:
    """Mean loss of a drawn shape; the reference guides are solved once per grid."""

    def __init__(self, goal: dict, layers: int):
        self.goal, self.layers, self.references = goal, layers, {}

    def field(self, outlines: list, port: dict) -> np.ndarray:
        from agentpic.backends.planar_fdtd import output_field

        goal = self.goal
        return output_field(
            outlines,
            **goal["stack"],
            input_width_um=port["width_um"],
            input_centre_um=port["centre_um"],
            region_um=tuple(goal["region_um"]),
            wavelengths_um=goal["wavelengths_um"],
            layers=self.layers,
        )["field"]

    def reference(self, port: dict) -> np.ndarray:
        """Field of a bare guide along the port's axis, on the grid of the device."""
        key = (port["centre_um"], port["width_um"])
        if key not in self.references:
            low, high = key[0] - key[1] / 2, key[0] + key[1] / 2
            self.references[key] = self.field(
                [[(-100, low), (100, low), (100, high), (-100, high)]], port
            )
        return self.references[key]

    def __call__(self, polygons: list) -> dict:
        from agentpic.backends.planar_fdtd import mode_power, mode_transmission

        goal, source = self.goal, self.goal["input"]
        launched = mode_power(self.reference(source))
        field = self.field(polygons, source)
        shares, amplitude = [], 0.0
        for port in goal["outputs"]:
            if not port["target"]:
                continue
            reference = self.reference(port)
            share = mode_transmission(field, reference) * mode_power(reference) / launched
            shares.append(share)
            amplitude = amplitude + np.sqrt(port["target"] * share)
        # Equals the total power when it is split as the targets ask, and less otherwise.
        return {
            "loss_db": float(-10 * np.log10(np.mean(amplitude**2))),
            "transmission": np.round(shares, 5).tolist(),
        }
