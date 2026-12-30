"""Heater model: conduction against a closed form, and stored evidence against the PDK."""

import json
import subprocess
from pathlib import Path

import pytest

from agentpic.ir import EngineeringIR
from agentpic.thermal import model_inputs, solve_heater, temperature
from agentpic.verification import verify_heating

ROOT = Path(__file__).resolve().parents[1]
PDK = json.loads((ROOT / "pdks/sin_demo_v1.json").read_text())
STACK = PDK["components"]["phase_shifter"]["heating"]


@pytest.fixture(scope="module")
def compiled():
    output = subprocess.check_output(
        ["node", "--import", "tsx", "core/src/cli.ts", "compile", "designs/mzi.json"], cwd=ROOT
    )
    return EngineeringIR.model_validate_json(output, strict=True)


def test_a_wide_heater_conducts_straight_down():
    # Two widths, so that the heat spreading at the edges cancels in the difference.
    height, k = 0.4, 1.38
    heating = {**STACK, "substrate_conductivity_w_per_m_k": 1e6}
    conductance = [
        1 / temperature((1.0, height), k, k, width, heating, grid_um=0.05, box_um=300.0)[3]
        for width in (100.0, 200.0)
    ]
    oxide = STACK["lower_cladding_um"] + height + STACK["gap_um"]
    assert conductance[1] - conductance[0] == pytest.approx(k * 100 / oxide, rel=1e-3)


def test_heat_reaches_the_guide_but_less_than_the_heater():
    x, y, field, rise = temperature((1.0, 0.4), 30.5, 1.38, 2.5, STACK, grid_um=0.05, box_um=300.0)
    guide = field[0, abs(y - 0.2).argmin()]
    assert 0 < guide < field.max() and field.max() == pytest.approx(rise)
    # Far to the side the chip stays much cooler than the guide.
    assert field[abs(x - 100).argmin(), abs(y - 0.2).argmin()] < 0.05 * guide


def test_stored_heater_evidence_must_match_the_process(compiled):
    def result(edit=lambda heating: None) -> str:
        ir: EngineeringIR = compiled.model_copy(deep=True)
        ir.netlist.instances[2].kind = "phase_shifter"
        edit(ir.technology)
        return verify_heating(ir)[0].status

    def heating(tech):
        return tech.components["phase_shifter"].heating

    assert result() == "pass"
    assert result(lambda t: setattr(heating(t), "half_wave_power_mw", 100.0)) == "fail"
    assert result(lambda t: setattr(heating(t), "gap_um", 1.0)) == "fail"
    assert result(lambda t: setattr(heating(t).source, "evidence", "pdks/none.json")) == "fail"
    assert (
        result(lambda t: setattr(t.materials["silicon_dioxide"].thermal, "index_per_k", 1e-5))
        == "fail"
    )
    assert verify_heating(compiled) == []


def test_the_stored_heater_power_is_what_the_solvers_give():
    pytest.importorskip("meow")
    found = solve_heater(
        model_inputs(PDK, "phase_shifter"), thermal_grid_um=0.1, optical_grid_um=0.05, box_um=300.0
    )
    assert found["half_wave_power_mw"] == pytest.approx(STACK["half_wave_power_mw"], rel=0.01)
