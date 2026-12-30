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


def one_sided_descent(
    score: Score,
    start: np.ndarray,
    rng: np.random.Generator,
    shortest: float = 0.01,
    explore: bool = False,
) -> None:
    """Rules read from the journals of rounds 2 and 3, not a textbook method.

    - A probe up and one down say the same, so each parameter is tried once, not twice.
    - Loss cannot fall below zero, so its square root is modelled and each step aims at zero.
    - The best steps were short: trust 0.08 at first, more only after a step that kept its promise.
    """
    from scipy.optimize import minimize

    n, radius, failed = len(start), 0.08, False
    points, values = [np.array(start, dtype=float)], [score(start)]
    for i in range(n):
        step = np.zeros(n)
        step[i] = 0.05 if start[i] < 0.5 else -0.05
        points.append(np.clip(start + step, 0, 1))
        values.append(score(points[-1]))
    while True:
        best = int(np.argmin(values))
        away = (np.array(points) - points[best]) / radius
        root = np.sqrt(np.maximum(values, 0))
        near = [i for i in np.argsort(np.linalg.norm(away, axis=1)) if i != best][: 2 * n + 1]
        # Through the nearest scores, the quadratic with the least curvature that explains them.
        z = away[near]
        system = np.block(
            [[(z @ z.T) ** 2 / 2 + 1e-3 * np.eye(len(z)), z], [z.T, -1e-9 * np.eye(n)]]
        )
        right = np.concatenate([root[near] - root[best], np.zeros(n)])
        solved = np.linalg.lstsq(system, right, rcond=1e-10)[0]
        slope, curvature = solved[len(z) :], (z.T * solved[: len(z)]) @ z

        if explore and failed:
            # Look along the direction the nearest scores say least about, on its promising side.
            lengths = np.linalg.norm(z, axis=1, keepdims=True)
            unknown = np.linalg.svd(z / np.maximum(lengths, 1))[2][-1]
            unknown = -unknown if unknown @ slope > 0 else unknown
            points.append(np.clip(points[best] + max(radius, 0.05) * unknown, 0, 1))
            values.append(score(points[-1]))
            failed = False
            continue

        def loss(d, slope=slope, curvature=curvature, floor=root[best]):
            value = max(floor + slope @ d + d @ curvature @ d / 2, 0)
            return value**2 + 1e-4 * d @ d, 2 * value * (slope + curvature @ d) + 2e-4 * d

        low, high = -points[best] / radius, (1 - points[best]) / radius
        downhill = -0.5 * slope / (np.linalg.norm(slope) + 1e-12)
        steps = []
        for guess in (np.zeros(n), downhill, 0.3 * rng.normal(size=n)):
            d = minimize(
                loss,
                np.clip(guess, low, high),
                jac=True,
                method="SLSQP",
                bounds=list(zip(low, high, strict=True)),
                constraints={"type": "ineq", "fun": lambda d: 1 - d @ d, "jac": lambda d: -2 * d},
            ).x
            steps.append(np.clip(d, low, high) / max(1, np.linalg.norm(d)))
        d = min(steps, key=lambda d: loss(d)[0])
        promised = values[best] - loss(d)[0]
        if min(np.linalg.norm(points[best] + radius * d - p) for p in points) < 2e-3:
            d = rng.normal(size=n)
            d /= np.linalg.norm(d)
        points.append(np.clip(points[best] + radius * d, 0, 1))
        values.append(score(points[-1]))
        gained = values[best] - values[-1]
        if gained > 0.5 * promised and np.linalg.norm(d) > 0.8:
            radius = min(0.5, 1.6 * radius)
        elif gained < 0.1 * promised:
            radius = max(shortest, 0.55 * radius)
            failed = True


def one_sided_strides(score: Score, start: np.ndarray, rng: np.random.Generator) -> None:
    """The same, but never stepping shorter than 0.05.

    In round 4 one_sided_descent led after 15 simulations, then its steps shrank to a fifth of
    this and it stood still. Round 5 showed that longer steps alone do not cure that.
    """
    one_sided_descent(score, start, rng, shortest=0.05)


def one_sided_explorer(score: Score, start: np.ndarray, rng: np.random.Generator) -> None:
    """one_sided_descent, but a failed step is followed by a look in the least known direction.

    The journals of rounds 4 and 5 show why the descent stood still: on one task its steps had
    covered about 3 of 10 directions, while COBYQA keeps all of them covered.
    """
    one_sided_descent(score, start, rng, explore=True)


FEW_SIMULATIONS = 20


def suited(simulations: int) -> Callable[[Score, np.ndarray, np.random.Generator], None]:
    """The strategy in use: only where a round proved another one better is it not COBYQA.

    Round 7 did so for 20 simulations, on practice and on unseen tasks. At 30 they were level.
    """
    return one_sided_explorer if simulations <= FEW_SIMULATIONS else cobyqa


STRATEGIES = {
    f.__name__: f
    for f in (
        cobyqa,
        cobyla,
        cobyla_wide,
        random_points,
        spread_then_cobyqa,
        surrogate,
        one_sided_descent,
        one_sided_strides,
        one_sided_explorer,
    )
}
