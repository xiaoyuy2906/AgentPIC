"""The electrode search against a known optimum; what the core rejects must never be simulated."""

import json
from pathlib import Path

import pytest

from agentpic.frequency_response import dc_resistance_ohm_per_m
from agentpic.ir import LineGoal
from agentpic.optimize_line import core, search

ROOT = Path(__file__).parents[1]
GOAL = ROOT / "goals/ltoi_100_gbaud.json"


@pytest.fixture
def goal():
    return LineGoal.model_validate_json(GOAL.read_text())


def bowl(simulated, feasible=lambda c: True):
    """Voltage with one minimum at 17 µm and 6.3 µm."""

    def run(candidates):
        simulated.extend(candidates)
        return [
            {
                **c,
                "vpi_v": 3 + 0.01 * (c["signal_width_um"] - 17) ** 2 + 2 * (c["gap_um"] - 6.3) ** 2
                if feasible(c)
                else None,
            }
            for c in candidates
        ]

    return run


def accept(candidates):
    return [{"candidate": c, "problems": []} for c in candidates]


def test_the_search_finds_a_known_optimum_without_repeating_itself(goal):
    simulated = []
    best, journal = search(goal, bowl(simulated), accept)
    assert best["signal_width_um"] == pytest.approx(17, abs=0.5)
    assert best["gap_um"] == pytest.approx(6.3, abs=0.1)
    assert len(journal) == len(simulated) <= goal.max_evaluations
    assert len({tuple(c.values()) for c in simulated}) == len(simulated)


def test_rejected_candidates_are_recorded_and_never_simulated(goal):
    def check(candidates):
        return [
            {"candidate": c, "problems": ["too close"] if c["gap_um"] < 6.5 else []}
            for c in candidates
        ]

    simulated = []
    best, journal = search(goal, bowl(simulated), check)
    assert min(c["gap_um"] for c in simulated) >= 6.5 <= best["gap_um"]
    assert any(j.get("rejected") == ["too close"] for j in journal)


def test_the_search_stops_at_its_budget_and_reports_when_nothing_works(goal):
    simulated = []
    search(goal.model_copy(update={"max_evaluations": 20}), bowl(simulated), accept)
    assert len(simulated) == 20
    assert search(goal, bowl([], feasible=lambda c: False), accept)[0] is None


def test_the_core_judges_candidates_before_any_simulation():
    good = {"signal_width_um": 16, "gap_um": 6}
    bad = [good | {"gap_um": 2}, good | {"signal_width_um": -1}, good | {"colour": 1}, {}]
    checked = core("line-candidates", GOAL, json.dumps([good, *bad]))
    assert [bool(c["problems"]) for c in checked] == [False, True, True, True, True]


def test_direct_current_resistance_counts_the_signal_and_both_grounds():
    line = {"signal_width_um": 10, "ground_width_um": 50, "thickness_um": 1}
    assert dc_resistance_ohm_per_m(line, 2e-8) == pytest.approx(2e-8 / 10e-12 + 2e-8 / 100e-12)
