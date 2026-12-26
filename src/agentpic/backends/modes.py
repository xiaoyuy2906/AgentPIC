"""Vector modes of a rib cross-section from tidy3d's local FDE solver, through meow (ADR-011).

Coordinates are in µm: x across the guide with the core centred at 0, y up from the lower face
of the film, z along propagation. Field components stay on their own Yee positions, so the
power and overlap integrals below need no interpolation of fields across material faces.
"""

from __future__ import annotations

import math

import numpy as np

from agentpic.backends.electrostatics import graded_axis


def rib_outline(section: dict) -> list[tuple[float, float]]:
    """Corners of the etched ridge, anticlockwise from the lower left."""
    low, high = section.get("slab_thickness_um") or 0.0, section["thickness_um"]
    run = (high - low) / math.tan(math.radians(section.get("sidewall_angle_deg", 90.0)))
    width = section["width_um"]
    # Half the drawn width at the height it refers to, then along the wall to both faces.
    up = {"top": 1.0, "mid_height": 0.5, "bottom": 0.0}[section.get("drawn_width_at", "mid_height")]
    bottom, top = width / 2 + up * run, width / 2 - (1 - up) * run
    if top <= 0:
        raise ValueError("The sidewalls meet below the top of the core")
    return [(-bottom, low), (bottom, low), (top, high), (-top, high)]


def film_outlines(section: dict, unbounded_um: float) -> list[list[tuple[float, float]]]:
    """Polygons of the film: the ridge and, for a rib, the unetched film below it."""
    outlines = [rib_outline(section)]
    if slab := section.get("slab_thickness_um"):
        half = (section.get("slab_width_um") or 2 * unbounded_um) / 2
        outlines.append([(-half, 0.0), (half, 0.0), (half, slab), (-half, slab)])
    return outlines


def optical_axis(low: float, high: float, steps: dict[float, tuple[float, float]]) -> np.ndarray:
    """Grid lines through every break, given as position: (step there, growth per µm away)."""
    points = sorted({low, high, *(b for b in steps if low < b < high)})
    lines = [low]
    for a, b in zip(points[:-1], points[1:], strict=True):
        x = np.linspace(a, b, 20001)
        size = np.min([s + g * abs(x - at) for at, (s, g) in steps.items()], axis=0)
        count = np.concatenate([[0.0], np.cumsum((1 / size[1:] + 1 / size[:-1]) / 2 * np.diff(x))])
        cells = math.ceil(count[-1])
        lines.extend(np.interp(np.arange(1, cells + 1) / cells * count[-1], count, x))
        lines[-1] = b
    return np.array(lines)


def solve_modes(
    section: dict,
    wavelength_um: float,
    film_index: tuple[float, float, float],
    cladding_index: float,
    grid_um: float,
    *,
    metals: list[tuple[float, float, float, float]] = (),
    metal_index: complex = 1.0,
    metal_grid_um: float = 0.005,
    window_um: tuple[float, float, float] = (4.5, 2.0, 2.5),
    num_modes: int = 4,
    target_index: float | None = None,
    index_shift=None,
):
    """Guided modes, highest effective index first.

    `metals` are (x_min, x_max, y_min, y_max) boxes. `window_um` is the half width, and the
    depth and height below and above the film. Light enters a metal by only some 10 nm, so its
    faces get their own `metal_grid_um`. `index_shift(x, y)` adds a change to the
    three film indices, for checking perturbation theory by solving again.
    """
    import meow as mw

    half, depth, height = window_um
    ridge = rib_outline(section)
    xs = sorted({0.0, *(round(p[0], 9) for p in ridge), *(m for b in metals for m in b[:2])})
    ys = sorted({0.0, *(p[1] for p in ridge), *(m for b in metals for m in b[2:])})
    top = section["thickness_um"] + height

    def axis(low: float, high: float, breaks: list[float], faces: set[float]) -> np.ndarray:
        if not metals:
            return graded_axis(low, high, breaks, grid_um, 1.04)
        steps = {b: (metal_grid_um, 0.25) if b in faces else (grid_um, 0.04) for b in breaks}
        return optical_axis(low, high, steps)

    x_faces = {m for b in metals for m in b[:2] if abs(m) < half}
    y_faces = {m for b in metals for m in b[2:]}
    mesh = mw.Mesh2D(x=axis(-half, half, xs, x_faces), y=axis(-depth, top, ys, y_faces))
    if index_shift is None:
        film = mw.AnisotropicIndexMaterial(
            name="film", nx=film_index[0], ny=film_index[1], nz=film_index[2]
        )
    else:

        def shifted(axis: int):
            return lambda x, y, z: film_index[axis] + index_shift(x, y)[axis]

        film = mw.SpatiallyVaryingMaterial(name="film", nx=shifted(0), ny=shifted(1), nz=shifted(2))
    big = 10 * (half + depth + top)
    structures = [
        mw.Structure2D(
            material=mw.IndexMaterial(name="cladding", n=cladding_index),
            geometry=mw.Rectangle(x_min=-big, x_max=big, y_min=-big, y_max=big),
            mesh_order=10,
        )
    ]
    for outline in film_outlines(section, big):
        structures.append(
            mw.Structure2D(
                material=film, geometry=mw.Polygon2D(poly=np.array(outline)), mesh_order=5
            )
        )
    for x0, x1, y0, y1 in metals:
        structures.append(
            mw.Structure2D(
                material=mw.IndexMaterial(name="metal", n=metal_index),
                geometry=mw.Rectangle(x_min=x0, x_max=x1, y_min=y0, y_max=y1),
                mesh_order=1,
            )
        )
    cs = mw.CrossSection(structures=structures, mesh=mesh, env=mw.Environment(wl=wavelength_um))
    return mw.compute_modes(
        cs, num_modes=num_modes, target_neff=target_index, post_process=lambda modes: modes
    )


def fundamental_te(modes, near: float | None = None):
    """The highest-index mode whose electric field is mostly along x, or the one nearest an index.

    Metal faces carry waves of their own whose index can lie above the guide's, so with
    electrodes the guide's mode is the one nearest its index without them.
    """
    found = [m for m in modes if np.sum(np.abs(m.Ex) ** 2) > 4 * np.sum(np.abs(m.Ey) ** 2)]
    if not found:
        raise ValueError("No quasi-TE mode among those computed")
    return found[0] if near is None else min(found, key=lambda m: abs(m.neff - near))


def dual_steps(lines: np.ndarray) -> np.ndarray:
    """Width of the cell centred on each grid line (all but the last line)."""
    steps = np.diff(lines)
    return (steps + np.concatenate([steps[:1], steps[:-1]])) / 2


def fill_fraction(outlines: list, x_edges, y_edges, samples: int = 8) -> np.ndarray:
    """Fraction of each rectangle covered by the union of convex polygons."""
    offsets = (np.arange(samples) + 0.5) / samples
    x = (x_edges[0][:, None] + (x_edges[1] - x_edges[0])[:, None] * offsets).ravel()
    y = (y_edges[0][:, None] + (y_edges[1] - y_edges[0])[:, None] * offsets).ravel()
    inside = np.zeros((len(x), len(y)), dtype=bool)
    for outline in outlines:
        part = np.ones_like(inside)
        for (ax, ay), (bx, by) in zip(outline, outline[1:] + outline[:1], strict=True):
            part &= (bx - ax) * (y[None, :] - ay) - (by - ay) * (x[:, None] - ax) >= 0
        inside |= part
    shape = (len(x_edges[0]), samples, len(y_edges[0]), samples)
    return inside.reshape(shape).mean(axis=(1, 3))


def guided_power(mode) -> float:
    """∫ Re(E × H*)·z dA, with each product at the Yee position both of its fields share."""
    x, y = np.asarray(mode.mesh.x), np.asarray(mode.mesh.y)
    dx, dy = np.diff(x), np.diff(y)
    along_x = np.real(mode.Ex * np.conj(mode.Hy)) * dx[:, None] * dual_steps(y)[None, :]
    along_y = np.real(mode.Ey * np.conj(mode.Hx)) * dual_steps(x)[:, None] * dy[None, :]
    return float(np.sum(along_x) - np.sum(along_y))
