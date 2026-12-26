"""FDTDX characterization: extrapolation, material data, evidence integrity and the slab check."""

import copy
import json
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest

from agentpic import characterize
from agentpic.backends.fdtd import core_fill, frame
from agentpic.characterize import (
    CRITERIA,
    DOMAIN_CHECK_LENGTHS_UM,
    GRIDS_UM,
    WAVELENGTH_OFFSETS_UM,
    richardson,
    sellmeier,
    slab_reference,
)
from agentpic.ir import EngineeringIR
from agentpic.verification import verify_models

ROOT = Path(__file__).resolve().parents[1]
PDK = json.loads((ROOT / "pdks/sin_demo_v1.json").read_text())


def test_richardson_recovers_a_known_limit_and_order():
    values = [1.5 + 0.3 * h**1.7 for h in GRIDS_UM]
    fit = richardson(GRIDS_UM, values)
    assert fit["observed_order"] == pytest.approx(1.7, abs=1e-6)
    assert fit["extrapolated"] == pytest.approx(1.5, abs=1e-9)


def test_sellmeier_data_reproduces_published_indices_at_1550_nm():
    assert sellmeier(PDK["materials"]["silicon_dioxide"], 1.55) == pytest.approx(1.44402, abs=1e-5)
    assert sellmeier(PDK["materials"]["silicon_nitride"], 1.55) == pytest.approx(1.99628, abs=1e-5)


def test_strip_mode_model_is_the_accepted_characterization_evidence():
    mode = PDK["cross_sections"]["strip"]["mode"]
    assert mode["source"]["kind"] == "characterization"
    evidence = json.loads((ROOT / mode["source"]["evidence"]).read_text())
    assert evidence["accepted"] and all(evidence["passed"].values())
    assert abs(evidence["validation"]["error"]) <= CRITERIA["slab_validation_error"]
    assert evidence["mode"]["effective_index"] == mode["effective_index"]
    assert evidence["mode"]["group_index"] == mode["group_index"]
    # Slab and channel at every grid and wavelength, then the channel in the longer domains.
    points = len(WAVELENGTH_OFFSETS_UM)
    assert len(evidence["runs"]) == points * (2 * len(GRIDS_UM) + len(DOMAIN_CHECK_LENGTHS_UM))


@pytest.fixture(scope="module")
def chain():
    output = subprocess.check_output(
        ["node", "--import", "tsx", "core/src/cli.ts", "compile", "designs/waveguide_chain.json"],
        cwd=ROOT,
    )
    return EngineeringIR.model_validate_json(output, strict=True)


def test_verification_accepts_matching_evidence_and_rejects_tampering(chain):
    status = {c.id: c.status for c in verify_models(chain)}
    assert status == {"mode_characterization": "pass", "electromagnetic_characterization": "pass"}
    for tamper in ("index", "evidence"):
        ir = chain.model_copy(deep=True)
        mode = ir.technology.cross_sections["strip"].mode
        if tamper == "index":
            mode.effective_index += 1e-4
        else:
            mode.source.evidence = "pdks/missing.json"
        found = {c.id: c.status for c in verify_models(ir)}
        assert found["mode_characterization"] == "fail", tamper


def test_fdtdx_reproduces_the_analytic_slab_within_the_validation_criterion():
    pytest.importorskip("fdtdx")
    import jax

    from agentpic.backends.fdtd import propagation_index

    core = sellmeier(PDK["materials"]["silicon_nitride"], 1.55)
    cladding = sellmeier(PDK["materials"]["silicon_dioxide"], 1.55)
    # As in a process where the circuit backend has already run.
    with jax.enable_x64(True):
        values = [
            propagation_index(1.55, core, cladding, None, 0.4, grid)["effective_index"]
            for grid in GRIDS_UM
        ]
    fit = richardson(GRIDS_UM, values)
    error = fit["extrapolated"] - slab_reference(1.55, core, cladding, 0.4)
    assert abs(error) <= CRITERIA["slab_validation_error"]


@pytest.mark.parametrize("angle", [70.0, 90.0, 105.0])
def test_core_fill_fractions_are_exact_for_a_sloped_off_grid_core(angle):
    width, thickness, grid, cells = 0.913, 0.387, 0.05, (30, 21)
    fill = core_fill(width, thickness, angle, grid, cells)
    assert fill.min() >= 0 and fill.max() <= 1
    assert fill.sum() * grid**2 == pytest.approx(width * thickness, rel=1e-12)
    # Every cell against dense sampling, which converges to the exact fraction.
    n = 200
    y, z = (((np.arange(c * n) + 0.5) / n - c / 2) * grid for c in cells)
    half_width = width / 2 - z / math.tan(math.radians(angle))
    inside = (np.abs(y)[:, None] < half_width) & (np.abs(z) < thickness / 2)
    sampled = inside.reshape(cells[0], n, cells[1], n).mean(axis=(1, 3))
    assert np.max(np.abs(fill - sampled)) < 0.006


@pytest.mark.parametrize("grid", GRIDS_UM)
def test_a_whole_cell_core_keeps_its_faces_on_cell_faces_at_every_grid(grid):
    cells = frame(1.0, 0.4, 90.0, grid)
    fill = core_fill(1.0, 0.4, 90.0, grid, (cells["y"], cells["z"]))
    assert np.all((np.abs(fill) < 1e-9) | (np.abs(fill - 1) < 1e-9))
    assert (cells["y"] - cells["source_y"]) % 2 == (cells["z"] - cells["source_z"]) % 2 == 0
    assert (cells["source_y"], cells["source_z"]) == (round(1.0 / grid), round(0.4 / grid))


def test_a_sloped_core_lies_between_rectangles_of_its_top_and_bottom_widths():
    pytest.importorskip("fdtdx")
    from agentpic.backends.fdtd import propagation_index

    angle, width, thickness, grid = 75.0, 1.0, 0.4, 0.05
    lean = thickness / math.tan(math.radians(angle))
    cells = frame(width - lean, thickness, 90.0, grid)

    def index(w, a):
        found = propagation_index(
            1.55, 1.9963, 1.4440, w, thickness, grid, sidewall_angle_deg=a, cells=cells
        )
        return found["effective_index"]

    top, sloped, bottom = index(width - lean, 90), index(width, angle), index(width + lean, 90)
    assert top < sloped < bottom
    assert (sloped - top) / (bottom - top) == pytest.approx(0.5, abs=0.2)


def test_the_sensitivity_budget_covers_every_declared_variation_and_adds_in_quadrature(
    monkeypatch,
):
    """With a linear stand-in for the solver, each contribution and their sum are known."""
    slopes = {"width": 0.1, "thickness": 0.5, "angle": 0.001, "cladding": 0.7}
    frames = []

    def linear(wl, core, cladding, width, thickness, grid, *, sidewall_angle_deg, cells):
        frames.append(cells)
        value = slopes["width"] * width + slopes["thickness"] * thickness
        value += slopes["angle"] * sidewall_angle_deg + slopes["cladding"] * cladding
        return {"effective_index": value}

    monkeypatch.setattr(characterize, "propagation_index", linear)
    monkeypatch.setattr(characterize, "version", lambda name: "test")
    pdk = copy.deepcopy(PDK)
    section = pdk["cross_sections"]["strip"]
    deviations = {"width_um": 0.02, "thickness_um": 0.01, "sidewall_angle_deg": 2.0}
    deviations["cladding_index"] = 0.003
    source = {"kind": "assumption"}
    section["variation"] = {
        k: {"standard_deviation": v, "source": source} for k, v in deviations.items()
    }
    terms = {
        role: {"name": section[f"{role}_material"]}
        | {"terms": pdk["materials"][section[f"{role}_material"]]["terms"]}
        for role in ("core", "cladding")
    }
    evidence = {
        "geometry": {"width_um": 1, "thickness_um": 0.4, "sidewall_angle_deg": 90.0},
        "materials": terms,
        "versions": {"fdtdx": "test"},
        "validation": {"group_index_error": 1e-4, "slab": [{"error": 2e-4}, {"error": -3e-4}]},
        "domain_length": {"group_index_spread": 3e-3, "effective_index_spread": 3e-4},
        "mode": {"effective_index": 1.6, "group_index": 2.0},
    }
    result = characterize.sensitivity(pdk, "strip", evidence)
    assert {i["quantity"] for i in result["items"]} == set(deviations)
    assert all(cells == frames[0] for cells in frames)
    expected = [0.1 * 0.02, 0.5 * 0.01, 0.001 * 2, 0.7 * 0.003, 3e-4, 3e-4 / math.sqrt(3)]
    assert result["effective_index"]["standard_uncertainty"] == pytest.approx(
        math.sqrt(sum(x**2 for x in expected)), rel=1e-9
    )
    evidence["geometry"]["width_um"] = 1.1
    with pytest.raises(ValueError, match="does not match the PDK geometry"):
        characterize.sensitivity(pdk, "strip", evidence)
