"""Quasi-static electric field of electrodes over an anisotropic dielectric cross-section.

Solves div(eps grad V) = 0 for a diagonal relative permittivity that is constant in each cell of
a rectilinear grid. scikit-fem provides the bilinear elements, the assembly and the solution; this
module only states the problem and returns the result on the caller's grid. Potentials live on the nodes and electrodes
are nodes of fixed potential, so electrode faces and corners lie exactly on grid lines. The outer
boundary carries the natural condition (no normal displacement), so the box must be large
compared with the electrode gap; callers check that by enlarging it.
"""

from __future__ import annotations

import numpy as np
from skfem import Basis, BilinearForm, ElementQuad0, ElementQuad1, MeshQuad, condense, solve

EPS0_F_PER_M = 8.8541878128e-12


@BilinearForm
def displacement(u, v, w):
    return w.ex * u.grad[0] * v.grad[0] + w.ey * u.grad[1] * v.grad[1]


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
    if eps_x.shape != (nx - 1, ny - 1) or eps_y.shape != eps_x.shape or fixed.shape != (nx, ny):
        raise ValueError("Permittivity must be given per cell and electrode potentials per node")
    if np.isnan(fixed).all():
        raise ValueError("At least one electrode potential is required")
    mesh = MeshQuad.init_tensor(x, y)
    # The library numbers nodes and cells its own way; find each one's place on our grid.
    node = np.searchsorted(x, mesh.p[0]), np.searchsorted(y, mesh.p[1])
    centre = mesh.p[:, mesh.t].mean(axis=1)
    cell = np.searchsorted(x, centre[0]) - 1, np.searchsorted(y, centre[1]) - 1

    basis = Basis(mesh, ElementQuad1(), intorder=3)
    permittivity = basis.with_element(ElementQuad0())
    k = displacement.assemble(
        basis,
        ex=permittivity.interpolate(eps_x[cell]),
        ey=permittivity.interpolate(eps_y[cell]),
    )
    known = fixed[node]
    electrodes = np.flatnonzero(~np.isnan(known))
    v = solve(*condense(k, x=np.nan_to_num(known), D=electrodes))
    # A bilinear gradient at the centre is its mean over the symmetric quadrature points.
    gradient = basis.interpolate(v).grad.mean(axis=2)

    potential, ex, ey = np.empty((nx, ny)), np.empty(eps_x.shape), np.empty(eps_x.shape)
    potential[node] = v
    ex[cell], ey[cell] = -gradient
    return {
        "potential": potential,
        # Fields in V/µm for coordinates in µm.
        "ex": ex,
        "ey": ey,
        "energy_j_per_m": 0.5 * float(v @ (k @ v)) * EPS0_F_PER_M,
    }
