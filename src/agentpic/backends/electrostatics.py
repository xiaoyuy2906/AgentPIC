"""Quasi-static electric field of electrodes over an anisotropic dielectric cross-section.

Solves div(eps grad V) = 0 for a diagonal relative permittivity that is constant in each cell of
a rectilinear grid, with bilinear finite elements. Potentials live on the nodes and electrodes
are nodes of fixed potential, so electrode faces and corners lie exactly on grid lines. The outer
boundary carries the natural condition (no normal displacement), so the box must be large
compared with the electrode gap; callers check that by enlarging it.
"""

from __future__ import annotations

import numpy as np
from scipy.sparse import coo_array
from scipy.sparse.linalg import spsolve

EPS0_F_PER_M = 8.8541878128e-12


def graded_axis(low: float, high: float, breaks: list[float], fine: float, growth: float = 1.1):
    """Grid lines through every break, `fine` apart next to breaks and geometrically coarser away."""
    points = sorted({low, high, *(b for b in breaks if low < b < high)})
    lines = [low]
    for a, b in zip(points[:-1], points[1:], strict=True):
        # The ends of the box are not material or metal edges, so spacing need not shrink there.
        left, right = a != low, b != high
        length, steps, total = b - a, [], 0.0
        while total < length:
            k = len(steps)
            steps.append(fine * growth ** (k // 2 if left and right else k))
            total += steps[-1]
        steps = np.array(steps) * length / total
        if left and right:
            steps = np.concatenate([steps[::2], steps[1::2][::-1]])
        elif right:
            steps = steps[::-1]
        lines.extend(a + np.cumsum(steps))
        lines[-1] = b
    return np.array(lines)


def solve_potential(
    x: np.ndarray, y: np.ndarray, eps_x: np.ndarray, eps_y: np.ndarray, fixed: np.ndarray
) -> dict:
    """Node potentials, cell-centre fields and stored energy.

    `eps_x` and `eps_y` are per cell, shaped (len(x)-1, len(y)-1); `fixed` holds the electrode
    potential at each node and NaN at free nodes.
    """
    nx, ny = len(x), len(y)
    dx, dy = np.diff(x)[:, None], np.diff(y)[None, :]
    if eps_x.shape != (nx - 1, ny - 1) or eps_y.shape != eps_x.shape or fixed.shape != (nx, ny):
        raise ValueError("Permittivity must be given per cell and electrode potentials per node")
    index = np.arange(nx * ny).reshape(nx, ny)
    corners = [index[:-1, :-1], index[1:, :-1], index[:-1, 1:], index[1:, 1:]]
    # Element matrices of the bilinear rectangle, corners ordered (0,0), (1,0), (0,1), (1,1).
    kx = np.array([[2, -2, 1, -1], [-2, 2, -1, 1], [1, -1, 2, -2], [-1, 1, -2, 2]]) / 6
    ky = np.array([[2, 1, -2, -1], [1, 2, -1, -2], [-2, -1, 2, 1], [-1, -2, 1, 2]]) / 6
    wx, wy = eps_x * dy / dx, eps_y * dx / dy
    rows, cols, values = [], [], []
    for i in range(4):
        for j in range(4):
            rows.append(corners[i].ravel())
            cols.append(corners[j].ravel())
            values.append((wx * kx[i, j] + wy * ky[i, j]).ravel())
    k = coo_array(
        (np.concatenate(values), (np.concatenate(rows), np.concatenate(cols))),
        shape=(nx * ny, nx * ny),
    ).tocsr()
    v = fixed.ravel().copy()
    free = np.isnan(v)
    if free.all():
        raise ValueError("At least one electrode potential is required")
    v[free] = 0.0
    v[free] = spsolve(k[free][:, free].tocsc(), -(k @ v)[free])
    energy = 0.5 * float(v @ (k @ v)) * EPS0_F_PER_M
    v = v.reshape(nx, ny)
    return {
        "potential": v,
        # Fields in V/µm for coordinates in µm.
        "ex": -((v[1:, :-1] + v[1:, 1:]) - (v[:-1, :-1] + v[:-1, 1:])) / (2 * dx),
        "ey": -((v[:-1, 1:] + v[1:, 1:]) - (v[:-1, :-1] + v[1:, :-1])) / (2 * dy),
        "energy_j_per_m": energy,
    }
