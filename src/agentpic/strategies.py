"""Search strategies: the one file an agent may rewrite to search better.

A strategy gets `score(u)`, which rates a point of the unit cube (lower is better), the start and
a seeded generator. It never sees the device, the solver or the budget: `score` ends the search
by raising when the simulations are spent. Whether a new strategy is better is decided by
`compare_strategies`, not here.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

Score = Callable[[np.ndarray], float]


def cobyqa(score: Score, start: np.ndarray, rng: np.random.Generator, step: float = 0.05) -> None:
    """Derivative-free trust region from the start (SciPy)."""
    from scipy.optimize import minimize

    minimize(
        score,
        start,
        method="COBYQA",
        bounds=[(0, 1)] * len(start),
        options={"initial_tr_radius": step, "final_tr_radius": 1e-3, "maxfev": 10**4},
    )


def cobyla(score: Score, start: np.ndarray, rng: np.random.Generator, step: float = 0.05) -> None:
    """Linear models need n + 1 scores before the first step; COBYQA's quadratic ones 2n + 1."""
    from scipy.optimize import minimize

    minimize(
        score,
        start,
        method="COBYLA",
        bounds=[(0, 1)] * len(start),
        options={"rhobeg": step, "tol": 1e-3, "maxiter": 10**4},
    )


def cobyla_wide(score: Score, start: np.ndarray, rng: np.random.Generator) -> None:
    """The same with a first step twice as long, for starts far from a good shape."""
    cobyla(score, start, rng, step=0.1)


def surrogate(score: Score, start: np.ndarray, rng: np.random.Generator) -> None:
    """Go where a cubic RBF surface (SciPy) through every score so far is lowest, near the best.

    COBYLA and COBYQA forget old points; the surface uses all of them and is useful after n + 1.
    """
    from scipy.interpolate import RBFInterpolator
    from scipy.optimize import minimize

    n, radius = len(start), 0.15
    points, values = [np.array(start)], [score(start)]
    for i in range(n):
        step = np.zeros(n)
        step[i] = 0.1 if start[i] < 0.5 else -0.1
        # Coordinate steps build on the best point so far, so that they also descend.
        points.append(np.clip(points[int(np.argmin(values))] + step, 0, 1))
        values.append(score(points[-1]))
    while True:
        best = int(np.argmin(values))
        surface = RBFInterpolator(np.array(points), np.array(values), kernel="cubic", degree=1)
        low, high = np.clip(points[best] - radius, 0, 1), np.clip(points[best] + radius, 0, 1)
        found = [
            minimize(lambda u: surface(u[None])[0], u0, bounds=list(zip(low, high, strict=True)))
            for u0 in (points[best], *rng.uniform(low, high, (4, n)))
        ]
        u = min(found, key=lambda r: r.fun).x
        if min(np.max(np.abs(u - p)) for p in points) < 1e-3:
            u = rng.uniform(low, high)
        value = score(u)
        radius = min(0.3, 1.5 * radius) if value < values[best] else max(0.02, 0.6 * radius)
        points.append(u)
        values.append(value)


def random_points(score: Score, start: np.ndarray, rng: np.random.Generator) -> None:
    """The reference every strategy must beat: unrelated points over the whole range."""
    while True:
        score(rng.random(len(start)))


def spread_then_cobyqa(score: Score, start: np.ndarray, rng: np.random.Generator) -> None:
    """Sixteen low-discrepancy points around the start, then the trust region from the best."""
    from scipy.stats import qmc

    offsets = qmc.Sobol(len(start), rng=rng).random(16) - 0.5
    points = [start, *(np.clip(start + 0.5 * o, 0, 1) for o in offsets)]
    cobyqa(score, min(points, key=score), rng)


STRATEGIES = {
    f.__name__: f
    for f in (cobyqa, cobyla, cobyla_wide, random_points, spread_then_cobyqa, surrogate)
}
