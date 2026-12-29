"""The shape search with a stand-in simulator, and its polygons against known areas."""

import json
from pathlib import Path

import numpy as np
import pytest

from agentpic.backends.planar_fdtd import core_fill, coverage, mode_transmission
from agentpic.evaluate_shape import Simulator, drawn, fingerprint, guide, makeable, outline
from agentpic.optimize_line import core
from agentpic.optimize_shape import search

GOAL = Path(__file__).parents[1] / "goals/soi_crossing.json"


@pytest.fixture(scope="module")
def goal():
    return core("shape-goal", GOAL)


def test_the_shape_search_improves_on_its_start_and_never_simulates_a_rejected_shape(goal):
    simulated = []

    def check(values):
        problems = ["too wide"] if values["w2"] > 1.4 else []
        return {"problems": problems, "shape": values}

    def simulate(values):
        simulated.append(values)
        return {"loss_db": 0.1 + (values["w1"] - 1.1) ** 2 + (values["w2"] - 1.6) ** 2}

    best, journal = search(goal, check, simulate)
    assert max(v["w2"] for v in simulated) <= 1.4 and any("rejected" in j for j in journal)
    assert abs(best["w1"] - 1.1) < abs(goal["start"]["w1"] - 1.1)
    assert best["w2"] > goal["start"]["w2"]
    assert len(simulated) <= goal["max_evaluations"]


def test_the_core_resolves_shapes_and_rejects_before_simulation(goal):
    good = goal["start"]
    checked = core("shape-candidates", GOAL, json.dumps([good, good | {"w1": 9}, {"w1": 1}]))
    assert [bool(c["problems"]) for c in checked] == [False, True, True]
    assert checked[0]["strips"][0]["stations"][1]["width_um"] == good["w1"]


def test_outlines_cover_the_area_they_describe():
    stations = [{"at_um": a, "centre_um": 0.0, "width_um": w} for a, w in ((0, 1.0), (1, 0.4))]
    strip = {"axis": "y", "mirrored": True, "stations": stations}
    points = np.array(outline(strip))
    assert np.ptp(points[:, 1]) == pytest.approx(2) and np.ptp(points[:, 0]) == pytest.approx(1)
    cell = 0.05
    x = (np.arange(60) - 29.5) * cell
    area = coverage([outline(strip)], x, x, cell).sum() * cell**2
    # Monotone cubic with zero slope at the mirror plane; the polygon area is the reference.
    a, b = points.T
    exact = abs(np.dot(a, np.roll(b, -1)) - np.dot(b, np.roll(a, -1))) / 2
    assert area == pytest.approx(exact, rel=5e-3)
    port = {"side": "west", "centre_um": 0.1, "width_um": 0.5}
    assert guide(port, (6, 6), 50)[:2] == [(-3.0, -0.15), (-50, -0.15)]


def test_gaps_too_narrow_to_make_are_filled_before_simulation():
    def box(x0, x1):
        return [(x0, 0), (x1, 0), (x1, 1), (x0, 1)]

    [filled], problems = makeable([box(0, 1), box(1.1, 2)], 0.15)
    assert not problems and np.ptp([x for x, _ in filled]) == pytest.approx(2, abs=0.01)
    separate, problems = makeable([box(0, 1), box(1.2, 2)], 0.15)
    assert not problems and len(separate) == 2
    assert makeable([box(0, 0.1)], 0.15)[1]


def test_a_ridge_with_sloped_walls_on_a_slab_has_the_right_volume():
    cell, thickness, slab, angle = 0.05, 0.3, 0.12, 70
    x, z = (np.arange(60) - 29.5) * cell, (np.arange(10) - 4.5) * cell
    top = [(-0.5, -0.4), (0.5, -0.4), (0.5, 0.4), (-0.5, 0.4)]
    fill = core_fill([top], x, x, z, cell, thickness, slab, angle)
    grown = 2 * np.linspace(0, (thickness - slab) / np.tan(np.radians(angle)), 1001)
    ridge = np.mean((1 + grown) * (0.8 + grown)) * (thickness - slab)
    assert fill.sum() * cell**3 == pytest.approx(ridge + slab * 3.0**2, rel=2e-3)
    assert fill.max() <= 1 + 1e-6 and not fill[:, :, abs(z) > 0.16].any()


def test_mode_transmission_keeps_only_the_reference_mode():
    rng = np.random.default_rng(1)
    reference = np.zeros((1, 4, 6, 6), complex)
    reference[0, 0, :3] = reference[0, 3, :3] = rng.random((3, 6)) + 1
    other = np.zeros_like(reference)
    other[0, 0, 3:] = other[0, 3, 3:] = 1
    field = 0.8j * reference + other
    assert mode_transmission(field, reference) == pytest.approx([0.64])


def test_fdtdx_passes_a_straight_guide_and_loses_light_at_a_gap():
    """The 3D adapter at its coarsest: ports and strips join, and only a real defect costs light."""
    pytest.importorskip("fdtdx")
    port = {"centre_um": 0, "width_um": 0.5}
    goal = {
        "stack": {"core_index": 3.47, "cladding_index": 1.44, "thickness_um": 0.22},
        "minimum_feature_um": 0.15,
        "wavelengths_um": [1.53, 1.57],
        "region_um": [1, 1.2],
        "input": {"side": "west", **port},
        "outputs": [{"side": "east", "target": 1, **port}],
        "mirror_y": True,
    }

    def strip(start, stop, centre=0):
        stations = [{"at_um": a, "centre_um": centre, "width_um": 0.5} for a in (start, stop)]
        return {"axis": "x", "mirrored": False, "stations": stations}

    simulate = Simulator(goal, 4)
    assert simulate(drawn(goal, [strip(-0.5, 0.5)])[0])["loss_db"] == pytest.approx(0, abs=1e-3)
    assert simulate(drawn(goal, [strip(-0.5, 0.2)])[0])["loss_db"] > 0.3
    # Off the axis every reference is a guide of its own; unlaunched, it must also pass its light.
    away = {
        **goal,
        "region_um": [1, 2],
        "mirror_y": False,
        "input": {**goal["input"], "centre_um": 0.4},
    }
    away["outputs"] = [{**goal["outputs"][0], "centre_um": 0.4}]
    assert Simulator(away, 4)(drawn(away, [strip(-0.5, 0.5, 0.4)])[0])["loss_db"] == pytest.approx(
        0, abs=1e-3
    )


def test_a_published_1x2_design_splits_the_light_evenly():
    pytest.importorskip("fdtdx")
    goal = core("shape-goal", GOAL.with_name("soi_1x2.json"))
    [start] = core("shape-candidates", GOAL.with_name("soi_1x2.json"), json.dumps([goal["start"]]))
    result = Simulator(goal, 4)(drawn(goal, start["strips"])[0])
    upper, lower = (t[0] for t in result["transmission"])
    # The coarsest grid costs about 0.2 dB; a mirror plane at y = 0 once made this 0.9 dB.
    assert upper == pytest.approx(lower, rel=0.05) and 0.94 < upper + lower < 1.005


def test_stored_search_results_were_scored_by_the_current_evaluator():
    """Change the scorer in its own commit, then run `optimize_shape --rescore` on each result."""
    pytest.importorskip("fdtdx")
    root = Path(__file__).parents[1]
    checked = 0
    for stored in sorted((root / "docs/data").glob("*.search.json")):
        result = json.loads(stored.read_text())
        if "outline_um" not in result:
            continue  # a search over electrodes, which has its own acceptance criteria
        goal = core("shape-goal", root / f"goals/{result['goal']}.json")
        assert result["evaluator"] == fingerprint(goal), stored.name
        checked += 1
    assert checked


def test_the_fingerprint_covers_what_is_scored_and_not_how_it_is_searched(goal):
    pytest.importorskip("fdtdx")
    name = fingerprint(goal)
    assert fingerprint({**goal, "max_evaluations": 5, "maximum_loss_db": 1}) == name
    assert fingerprint({**goal, "minimum_feature_um": 0.1}) != name
