"""Electro-optic modulation: field solver, line constants, Pockels overlap and evidence."""

import json
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.special import ellipk

from agentpic.backends.electrostatics import EPS0_F_PER_M, graded_axis, solve_potential
from agentpic.backends.modes import fill_fraction, film_outlines, rib_outline
from agentpic.electro_optic import (
    C_M_PER_S,
    applied_field,
    conductor_loss_np_per_m,
    film_indices,
    line_constants,
    loaded_line,
    modulation_response,
)
from agentpic.ir import PDK

ROOT = Path(__file__).resolve().parents[1]
PDK_DATA = json.loads((ROOT / "pdks/lnoi400.json").read_text())
LINE = PDK_DATA["electrodes"]["cpw_10_4"]
TANTALATE = json.loads((ROOT / "pdks/ltoi300.json").read_text())


def test_the_lithium_niobate_pdk_states_principal_indices_and_refuses_isotropic_use():
    PDK.model_validate_json((ROOT / "pdks/lnoi400.json").read_text(), strict=True)
    film = PDK_DATA["materials"]["lithium_niobate"]
    section = PDK_DATA["cross_sections"]["rwg2500"]
    ordinary, extraordinary = film_indices(section, film, 1.55)
    assert ordinary == pytest.approx(2.2111, abs=2e-4)
    assert extraordinary == pytest.approx(2.1376, abs=2e-4)
    with pytest.raises(ValueError, match="optic axis across the guide"):
        film_indices({**section, "optic_axis": "vertical"}, film, 1.55)
    with pytest.raises(ValueError, match="optic axis across the guide"):
        film_indices(section, PDK_DATA["materials"]["silicon_dioxide"], 1.55)


@pytest.mark.parametrize("substrate", [(3.9, 3.9), (27.9, 44.0)])
def test_field_solver_reproduces_the_conformal_map_capacitance(substrate):
    a, b, c = 5.0, 9.0, 189.0
    eps_x, eps_y = substrate
    x, y = graded_axis(0, 1000, [a, b, c], 0.0125), graded_axis(-1000, 1000, [0], 0.0125)
    below = ((y[:-1] + y[1:]) / 2 < 0) * np.ones((len(x) - 1, 1))
    fixed = np.full((len(x), len(y)), np.nan)
    face = int(np.argmin(abs(y)))
    fixed[x <= a + 1e-9, face] = 1
    fixed[(x >= b - 1e-9) & (x <= c + 1e-9), face] = 0
    found = solve_potential(x, y, 1 + (eps_x - 1) * below, 1 + (eps_y - 1) * below, fixed)
    k = c / b * math.sqrt((b * b - a * a) / (c * c - a * a))
    # An anisotropic half space acts as the geometric mean of its principal permittivities.
    exact = 2 * EPS0_F_PER_M * (1 + math.sqrt(eps_x * eps_y)) * ellipk(1 - k * k) / ellipk(k * k)
    assert 4 * found["energy_j_per_m"] == pytest.approx(exact, rel=1e-3)


def test_drawn_width_reference_and_slab_width_shape_the_rib():
    section = PDK_DATA["cross_sections"]["rwg2500"]
    ridge = rib_outline(section)
    run = 0.2 / math.tan(math.radians(77))
    assert ridge[1][0] == pytest.approx(1.25 + run) and ridge[2][0] == pytest.approx(1.25)
    slab = film_outlines(section, 50)[1]
    assert slab[1] == (5.0, 0.0)
    cell = (np.array([-10.0]), np.array([10.0])), (np.array([0.0]), np.array([0.4]))
    area = fill_fraction(film_outlines(section, 50), *cell, samples=400)[0, 0] * 8.0
    assert area == pytest.approx(10 * 0.2 + (2.5 + run) * 0.2, rel=5e-3)


def test_incremental_inductance_gives_the_parallel_plate_loss():
    width, gap, recess = 100e-6, 2e-6, 0.01e-6
    capacitance = [EPS0_F_PER_M * width / g for g in (gap, gap + 2 * recess)]
    impedance = line_constants(capacitance[0], capacitance[0])["impedance_ohm"]
    rho, f = 2.214e-8, 50e9
    loss = conductor_loss_np_per_m(*capacitance, recess * 1e6, impedance, rho, f)
    resistance = math.sqrt(math.pi * f * 4e-7 * math.pi * rho)
    assert loss == pytest.approx(resistance / (impedance * width), rel=1e-6)


def test_response_has_its_walk_off_and_loss_limits():
    assert modulation_response(1e3, 0.01, 0, 0.0) == pytest.approx(1)
    f, dn = 40e9, 0.2
    walk_off = math.pi * f * dn * 0.01 / C_M_PER_S
    expected = abs(math.sin(walk_off) / walk_off)
    assert modulation_response(f, 0.01, 0, dn) == pytest.approx(expected)
    assert modulation_response(f, 0.01, 50, 0) == pytest.approx((1 - math.exp(-0.5)) / 0.5)


def test_line_agrees_with_the_foundry_measurement_reported_at_65_ghz():
    """Flexcompute's PhotonForge EO-MZM example reports the foundry's measured index of about
    1.88 and 55.6 ohm for this line; nothing here is fitted to them."""
    loaded, vacuum = (
        applied_field(PDK_DATA, LINE, 0.04, vacuum=v)["capacitance_f_per_m"] for v in (False, True)
    )
    recessed = applied_field(PDK_DATA, LINE, 0.04, vacuum=True, recess_um=0.02)
    constants = line_constants(loaded, vacuum)
    rho = PDK_DATA["materials"]["gold"]["resistivity_ohm_m"]["value"]
    loss = conductor_loss_np_per_m(
        vacuum, recessed["capacitance_f_per_m"], 0.02, constants["impedance_ohm"], rho, 65e9
    )
    line = loaded_line(constants, loss, 65e9)
    assert line["microwave_index"] == pytest.approx(1.88, rel=0.04)
    assert line["impedance_ohm"] == pytest.approx(55.6, rel=0.04)


def test_the_lithium_tantalate_indices_follow_the_measurements_they_are_fitted_to():
    PDK.model_validate_json((ROOT / "pdks/ltoi300.json").read_text(), strict=True)
    film = TANTALATE["materials"]["lithium_tantalate"]
    section = TANTALATE["cross_sections"]["rwg2500"]
    # Bond (1965), ordinary and extraordinary.
    for wavelength, measured in ((1.4, (2.1236, 2.1273)), (1.6, (2.1174, 2.1213))):
        assert film_indices(section, film, wavelength) == pytest.approx(measured, abs=1e-3)


@pytest.mark.parametrize(
    ("pdk", "name"),
    [(p, n) for p in (PDK_DATA, TANTALATE) for n in sorted(p["electrodes"])],
    ids=lambda v: v if isinstance(v, str) else v["name"],
)
def test_modulation_models_are_accepted_evidence_for_the_current_pdk(pdk, name):
    line = pdk["electrodes"][name]
    model = line.get("modulation")
    if model is None:
        # Electrodes whose characterization was refused stay without a model.
        refused = json.loads((ROOT / f"pdks/{pdk['name']}.{name}.modulation.json").read_text())
        assert not refused["accepted"]
        return
    evidence = json.loads((ROOT / model["source"]["evidence"]).read_text())
    assert evidence["accepted"] and all(evidence["passed"].values())
    assert evidence["modulation"] == {k: v for k, v in model.items() if k != "source"}
    inputs = evidence["inputs"]
    assert inputs["line"] == {k: v for k, v in line.items() if k != "modulation"}
    assert inputs["cross_section"] == {
        k: v for k, v in pdk["cross_sections"][line["cross_section"]].items() if k != "mode"
    }
    assert all(pdk["materials"][n] == m for n, m in inputs["materials"].items())


def test_mode_overlap_matches_modes_solved_again_and_the_recorded_result():
    pytest.importorskip("meow")
    from agentpic.characterize_modulator import CRITERIA, perturbation_check, slab_check
    from agentpic.electro_optic import solve_modulator
    from agentpic.materials import principal_indices

    section = PDK_DATA["cross_sections"]["rwg2500"]
    film = PDK_DATA["materials"]["lithium_niobate"]
    ordinary, extraordinary = film_indices(section, film, 1.55)
    cladding = principal_indices(PDK_DATA["materials"]["silicon_dioxide"], 1.55)[0]
    slab = slab_check((extraordinary, ordinary, ordinary), cladding, 0.4, 0.03)
    assert abs(slab["error"]) <= CRITERIA["anisotropic_slab_index_error"]
    check = perturbation_check(PDK_DATA, section, 0.05)
    assert abs(check["relative_error"]) <= CRITERIA["perturbation_relative_error"]
    found = solve_modulator(PDK_DATA, LINE, optical_grid_um=0.05, static_grid_um=0.04)
    assert found["single_arm_vpi_length_v_cm"] == pytest.approx(
        LINE["modulation"]["single_arm_vpi_length_v_cm"], rel=0.01
    )


def test_lithium_tantalate_model_reproduces_a_published_modulator():
    """arXiv:2407.16324 measured 2.8 V·cm and a microwave index of 2.22 at 50 GHz on half-etched
    600 nm film with silver electrodes; nothing here is fitted to them."""
    pytest.importorskip("meow")
    from agentpic.electro_optic import solve_modulator

    pdk = json.loads(json.dumps(TANTALATE))
    pdk["cross_sections"]["rwg2500"].update(
        width_um=1.2, thickness_um=0.6, slab_thickness_um=0.3, slab_width_um=None
    )
    line = {
        **pdk["electrodes"]["cpw_22_6"],
        "signal_width_um": 19.0,
        "ground_width_um": 180.0,
        "height_um": 0.3,
        "lower_cladding_um": 4.7,
        "upper_cladding_um": 1.4,
    }
    found = solve_modulator(pdk, line, optical_grid_um=0.05, static_grid_um=0.04)
    assert found["single_arm_vpi_length_v_cm"] / 2 == pytest.approx(2.8, rel=0.1)
    silver_ohm_m = 1.55e-8
    loss = conductor_loss_np_per_m(
        found["vacuum_capacitance_f_per_m"],
        found["recessed_vacuum_capacitance_f_per_m"],
        found["recess_um"],
        found["impedance_ohm"],
        silver_ohm_m,
        50e9,
    )
    assert loaded_line(found, loss, 50e9)["microwave_index"] == pytest.approx(2.22, rel=0.04)
