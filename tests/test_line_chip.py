"""Electro-optic lines as made: stored results return, and errors act in the right direction."""

import json
import subprocess
from pathlib import Path

import pytest

from agentpic.ir import EngineeringIR
from agentpic.line_chip import measure

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("name", ["mzm_ltoi", "mzm_ltoi_fast"])
def test_a_line_without_errors_has_the_stored_bandwidth_at_any_length(name):
    """Both designs share electrodes; the sections are those of whichever was stored first."""
    command = ["node", "--import", "tsx", "core/src/cli.ts", "compile", f"designs/{name}.json"]
    output = subprocess.check_output(command, cwd=ROOT)
    ir = EngineeringIR.model_validate_json(output, strict=True)
    stored = json.loads((ROOT / f"docs/data/{name}.frequency.json").read_text())
    ideal = measure(ir, 1.0, 1.0)
    expected = stored["bandwidth_3db_ghz"]["with_pads_50_ohm"]
    assert ideal["bandwidth_ghz"] == pytest.approx(expected, rel=0.01)
    made = measure(ir, 0.9, 1.3)
    assert made["half_wave_voltage_v"] == pytest.approx(ideal["half_wave_voltage_v"] / 0.9)
    assert made["bandwidth_ghz"] < ideal["bandwidth_ghz"]
