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


STRATEGIES = {f.__name__: f for f in (cobyqa, random_points, spread_then_cobyqa)}
