"""Virtual chips: no errors change nothing, errors change what they should."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from agentpic.backends.circuit import simulate
from agentpic.ir import EngineeringIR
from agentpic.pdk import component, coupled_length
from agentpic.virtual_chip import measure, sensitivities, with_errors

ROOT = Path(__file__).resolve().parent.parent
NONE = {"width_nm": 0, "thickness_nm": 0, "core_index": 0, "local_width_nm": 0, "seed": 1}
LIMITS = {"maximum_heater_mw": 150, "maximum_heater_rise_k": 300}
CHANNELS = [
    {"wavelength_nm": 1540, "output_port": "out0"},
    {"wavelength_nm": 1560, "output_port": "out1"},
]


@pytest.fixture(scope="module")
def ir():
    command = ["node_modules/.bin/tsx", "core/src/cli.ts", "compile", "designs/wdm_2ch.json"]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    return EngineeringIR.model_validate_json(done.stdout, strict=True)


def test_a_chip_without_errors_is_the_simulated_design(ir):
    found = measure(ir, NONE, "in0", CHANNELS, LIMITS)
    result = simulate(ir)
    s = np.abs(np.array(result["s_real"]) + 1j * np.array(result["s_imag"])) ** 2
    ports, wavelengths = result["ports"], result["wavelength_nm"]
    for power, c in zip(found["as_made"], CHANNELS, strict=True):
        row = int(np.argmin(np.abs(np.array(wavelengths) - c["wavelength_nm"])))
        expected = s[row, ports.index(c["output_port"]), ports.index("in0")]
        assert power == pytest.approx(expected, abs=1e-9)


def test_one_heater_repairs_an_error_of_one_sign_only(ir):
    chips = [{**NONE, "core_index": e} for e in (-0.006, 0.006)]
    results = [measure(ir, c, "in0", CHANNELS, LIMITS) for c in chips]
    assert all(min(r["as_made"]) < 0.95 for r in results)
    # More index adds phase, as the heater does; only the lack of it can be made up.
    assert min(results[0]["calibrated"]) > 0.99 > 0.95 > min(results[1]["calibrated"])


def test_errors_change_the_coupling_and_not_the_drawn_coupler(ir):
    law = component(ir, "ideal_coupler").coupling
    chip = with_errors(ir, {**NONE, "thickness_nm": 10}, sensitivities(ir))
    made = component(chip, "ideal_coupler").coupling
    before, after = (
        next(i for i in x.netlist.instances if i.kind == "ideal_coupler").coupling_ratio
        for x in (ir, chip)
    )
    assert after < before  # a thicker core holds its light better
    assert coupled_length(made, after) == pytest.approx(coupled_length(law, before), abs=0.002)


def test_the_solved_sensitivities_belong_to_the_guide_in_the_pdk():
    solved = json.loads((ROOT / "pdks/sin_demo_v1.strip.sensitivity.json").read_text())
    for quantity, value in solved["pdk"].items():
        assert solved["nominal"][quantity] == pytest.approx(value, rel=0.005), quantity


def test_another_solver_shifts_the_light_only_by_what_it_finds(ir):
    def light(change):
        return measure(ir, NONE, "in0", CHANNELS, LIMITS, solver_change=change)["as_made"]

    same = {"effective_index": 0, "group_index": 0, "per_um": 0}
    assert light(same) == pytest.approx(light(None), abs=1e-12)
    assert min(light(same | {"effective_index": 0.01})) < 0.9


def program(challenge: str, channels: list, tmp_path) -> tuple[dict, EngineeringIR]:
    """What a challenge's program designs for these channels, and the same compiled."""
    task = json.dumps({"input_port": "in0", "channels": channels})
    python = [sys.executable, str(ROOT / "challenges" / challenge / "policy.py")]
    design = subprocess.run(python, input=task, capture_output=True, text=True, check=True).stdout
    file = tmp_path / "design.json"
    file.write_text(design)
    command = ["node", "--import", "tsx", "core/src/cli.ts", "compile", str(file)]
    compiled = subprocess.check_output(command, cwd=ROOT)
    return json.loads(design), EngineeringIR.model_validate_json(compiled, strict=True)


@pytest.mark.parametrize("spacing", [-15, 5])
def test_four_wavelengths_without_errors_leave_at_their_own_outputs(spacing, tmp_path):
    channels = [{"wavelength_nm": 1555 + spacing * i, "output_port": f"out{i}"} for i in range(4)]
    _, four = program("four_wavelengths_made", channels, tmp_path)
    limits = {"maximum_heater_mw": 450, "maximum_heater_rise_k": 300}
    assert min(measure(four, NONE, "in0", channels, limits)["as_made"]) > 0.97


@pytest.mark.parametrize("share", [0.1, 0.9])
def test_a_splitter_keeps_its_share_and_heaters_bring_it_back(share, tmp_path):
    channels = [
        {"wavelength_nm": 1550 + o, "output_port": "out1", "power": share} for o in (-25, 0, 25)
    ]
    _, splitter = program("splitter_made", channels, tmp_path)
    drawn = measure(splitter, NONE, "in0", channels, LIMITS)["as_made"]
    assert drawn == pytest.approx([share] * 3, abs=0.02)
    # Arms that differ by 20 nm in width on average: wrong as made, right once heated.
    chip = NONE | {"local_width_nm": 15, "seed": 3}
    made = measure(splitter, chip, "in0", channels, LIMITS)
    assert max(abs(p - share) for p in made["as_made"]) > 0.03
    assert made["calibrated"] == pytest.approx([share] * 3, abs=0.03)


def test_a_ring_without_errors_drops_its_channel_and_passes_the_neighbours(tmp_path):
    channels = [
        {"wavelength_nm": 1550 + offset, "output_port": port}
        for offset, port in (
            (0, "out1"),
            (-0.05, "out1"),
            (0.05, "out1"),
            (-4, "out0"),
            (4, "out0"),
        )
    ]
    design, ring = program("ring_filter_made", channels, tmp_path)
    limits = {"maximum_heater_mw": 300, "maximum_heater_rise_k": 300}
    powers = measure(ring, NONE, "in0", channels, limits)["as_made"]
    share = design["circuit"]["instances"][0]["coupling_ratio"]
    assert powers[0] > 0.99 and min(powers[1:3]) > 0.85
    assert powers[3:] == pytest.approx([1 - (share / (2 - share)) ** 2] * 2, abs=0.01)
