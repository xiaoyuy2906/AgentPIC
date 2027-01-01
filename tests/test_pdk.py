"""The PDK data file must agree with the cells and models the backends actually provide."""

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from agentpic.backends.circuit import simulate
from agentpic.backends.layout import build_layout
from agentpic.circuit_reference import circuit_reference
from agentpic.ir import PDK, EngineeringIR, PDKComponent, Splitting
from agentpic.pdk import coupled_length, coupled_share
from agentpic.verification import core_pieces, verify_splitting

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def compiled():
    output = subprocess.check_output(
        ["node", "--import", "tsx", "core/src/cli.ts", "compile", "designs/mzi.json"], cwd=ROOT
    )
    return EngineeringIR.model_validate_json(output, strict=True)


def test_pdk_data_file_validates_against_the_generated_contract():
    pdk = PDK.model_validate_json((ROOT / "pdks/sin_demo_v1.json").read_text(), strict=True)
    assert pdk.cross_sections["strip"].mode.source.kind == "characterization"
    assert pdk.components["ideal_coupler"].source.kind == "characterization"
    assert pdk.materials["silicon_nitride"].source.kind == "literature"
    assert {p.name for p in pdk.components["ideal_coupler"].ports} == {"o1", "o2", "o3", "o4"}


def test_a_cell_that_disagrees_with_its_declared_ports_is_a_pdk_error(compiled, tmp_path):
    ir = compiled.model_copy(deep=True)
    ir.technology.components["ideal_coupler"].ports[2].position_um = (23.0, 3.25)
    with pytest.raises(ValueError, match="port o3 is not where the PDK says"):
        build_layout(ir, tmp_path)


def test_a_model_the_backend_does_not_implement_is_rejected(compiled):
    ir = compiled.model_copy(deep=True)
    ir.technology.components["waveguide"].model.version = "calibrated_waveguide_v9"
    with pytest.raises(ValueError, match="does not implement waveguide calibrated_waveguide_v9"):
        simulate(ir)


def test_simulation_uses_the_pdk_mode_model(compiled):
    ir = compiled.model_copy(deep=True)
    baseline = simulate(ir)
    ir.technology.cross_sections["strip"].mode.effective_index += 0.01
    shifted = simulate(ir)
    assert json.dumps(baseline["s_real"]) != json.dumps(shifted["s_real"])


def test_a_sampled_coupler_carries_its_simulated_loss_through_the_circuit(compiled):
    ir = compiled.model_copy(deep=True)
    coupler = ir.technology.components["ideal_coupler"]
    coupler.coupling = None
    coupler.model.name, coupler.model.version = "ideal_coupler", "ideal_coupler_v1"
    lossless = np.array(simulate(ir)["s_real"]) + 1j * np.array(simulate(ir)["s_imag"])
    coupler.model.name, coupler.model.version = "sampled_coupler", "sampled_coupler_v1"
    low, high = coupler.validity.wavelength_um
    coupler.splitting = Splitting(wavelength_um=[low, high], bar=[0.45, 0.45], cross=[0.45, 0.45])
    result = simulate(ir)
    found = np.array(result["s_real"]) + 1j * np.array(result["s_imag"])
    # Two couplers in series, each passing 0.9 of the light in the same ratio as the ideal one.
    assert np.abs(found) ** 2 == pytest.approx(0.81 * np.abs(lossless) ** 2, abs=1e-12)
    coupler.splitting = Splitting(wavelength_um=[low, high], bar=[0.4, 0.5], cross=[0.45, 0.4])
    result = simulate(ir)
    found = np.array(result["s_real"]) + 1j * np.array(result["s_imag"])
    reference = circuit_reference(ir, np.array(result["wavelength_nm"]))
    assert found == pytest.approx(reference, abs=1e-10)


@pytest.mark.parametrize("process", ["ltoi300", "lnoi400"])
def test_simulated_splitting_must_match_its_evidence(compiled, process):
    ir = compiled.model_copy(deep=True)
    pdk = json.loads((ROOT / f"pdks/{process}.json").read_text())
    ir.technology.name = pdk["name"]
    ir.technology.components["ideal_coupler"] = PDKComponent.model_validate_json(
        json.dumps(pdk["components"]["ideal_coupler"]), strict=True
    )
    records, problems = verify_splitting(ir)
    assert len(records) == 1 and not problems
    ir.technology.components["ideal_coupler"].splitting.bar[0] += 0.01
    assert verify_splitting(ir)[1]
    ir.technology.components["ideal_coupler"].splitting.bar[0] -= 0.01
    ir.technology.components["ideal_coupler"].cell.settings["length_mmi"] = 68
    assert verify_splitting(ir)[1]


def test_the_coupling_law_must_reproduce_its_simulations(compiled):
    ir = compiled.model_copy(deep=True)
    records, problems = verify_splitting(ir)
    assert not problems and records[0]["fit_error"] < 0.003
    ir.technology.components["ideal_coupler"].coupling.per_um[2] *= 1.02
    assert any("misses" in p for p in verify_splitting(ir)[1])
    ir = compiled.model_copy(deep=True)
    ir.technology.components["ideal_coupler"].cell.settings["gap"] = 0.6
    assert verify_splitting(ir)[1] == ["ideal_coupler: evidence describes another cell"]


def test_a_coupler_is_drawn_and_simulated_at_the_length_its_ratio_needs(compiled, tmp_path):
    ir = compiled.model_copy(deep=True)
    law = ir.technology.components["ideal_coupler"].coupling
    ratios = {"splitter": 0.1, "combiner": 0.9}
    for i in ir.netlist.instances:
        if i.name in ratios:
            i.coupling_ratio = ratios[i.name]
    ports = build_layout(ir, tmp_path)["ports"]
    for name, ratio in ratios.items():
        length = ports[name]["o4"]["center_um"][0] - ports[name]["o1"]["center_um"][0] - 44
        assert length == pytest.approx(coupled_length(law, ratio), abs=1e-6)
        assert coupled_share(law, length, 1.55) == pytest.approx(ratio, abs=1e-4)
    assert core_pieces(ir) == 2  # each arm with its own guide through both couplers
    # The longest wavelengths couple past full transfer, where the amplitude changes sign.
    result = simulate(ir)
    found = np.array(result["s_real"]) + 1j * np.array(result["s_imag"])
    wavelengths = np.array(result["wavelength_nm"])
    assert found == pytest.approx(circuit_reference(ir, wavelengths), abs=1e-10)


def test_the_path_through_the_bends_is_that_of_the_drawn_cell():
    import gdsfactory as gf

    gf.gpdk.PDK.activate()
    used = json.loads((ROOT / "pdks/sin_demo_v1.json").read_text())["components"]["ideal_coupler"]
    cell = used["cell"]["settings"]
    rise = cell["dy"] / 2 - (cell["gap"] + 1) / 2
    bend = gf.components.bend_s(size=(cell["dx"], rise), cross_section="strip")
    assert used["coupling"]["access_path_um"] == pytest.approx(2 * bend.info["length"], abs=0.002)
