"""The overlap integral against the closed form for two Gaussian beams."""

from types import SimpleNamespace

import numpy as np
import pytest

from agentpic.fibre_tip import beam_overlap


def gaussian(diameter, height=0.0):
    """A made-up mode with Gaussian fields, on an uneven grid as the solver uses."""
    lines = 8 * np.sinh(np.linspace(-2, 2, 401)) / np.sinh(2)
    centre = (lines[1:] + lines[:-1]) / 2
    r2 = centre[:, None] ** 2 + (lines[None, :-1] - height) ** 2
    field = np.exp(-r2 / (diameter / 2) ** 2)
    return SimpleNamespace(mesh=SimpleNamespace(x=lines, y=lines), Ex=3 * field, Hy=0.2 * field)


@pytest.mark.parametrize("diameter", [1.5, 2.5, 4.0])
def test_overlap_of_two_gaussians_matches_the_formula(diameter):
    expected = (2 * diameter * 2.5 / (diameter**2 + 2.5**2)) ** 2
    assert beam_overlap(gaussian(diameter), 2.5, 0.0) == pytest.approx(expected, abs=1e-4)


def test_a_beam_at_the_wrong_height_loses_light_as_the_formula_says():
    # Two equal beams a distance d apart: exp(-d² / w²) with w half the diameter.
    expected = np.exp(-(0.5**2) / 1.25**2)
    assert beam_overlap(gaussian(2.5), 2.5, 0.5) == pytest.approx(expected, abs=1e-4)


def test_the_solved_tip_repeats_the_recorded_loss():
    pytest.importorskip("meow")
    from pathlib import Path

    from agentpic.fibre_tip import solve_tip
    from agentpic.materials import principal_indices
    from agentpic.optimize_line import core

    compiled = core("fibre-tip-goal", Path(__file__).parents[1] / "goals/ltoi_fibre_tip.json")
    ordinary, extraordinary = principal_indices(compiled["film"], 1.55)
    cladding, _ = principal_indices(compiled["cladding"], 1.55)
    indices = (extraordinary, ordinary, ordinary)
    found = solve_tip((0.8, compiled["thickness_um"], indices, cladding, 1.55, 2.5, 0.04))
    assert -10 * np.log10(found["overlap"]) == pytest.approx(0.32, abs=0.03)
