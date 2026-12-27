"""The checks on a push-pull line must fail when its GDS or its evidence is wrong."""

import subprocess
from pathlib import Path

import numpy as np
import pytest

from agentpic.backends.layout import build_layout
from agentpic.circuit_reference import line_access_length
from agentpic.ir import EngineeringIR
from agentpic.push_pull import PushPullLine
from agentpic.verification import verify_geometry, verify_modulation

ROOT = Path(__file__).parents[1]
CORE, FILM, METAL = (2, 0), (3, 0), (21, 0)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    command = ["node", "--import", "tsx", "core/src/cli.ts", "compile", "designs/mzm.json"]
    compiled = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    ir = EngineeringIR.model_validate_json(compiled.stdout)
    directory = tmp_path_factory.mktemp("line")
    return ir, build_layout(ir, directory), directory


def shift(layer):
    import klayout.db as kdb

    return lambda layout, top: top.shapes(layout.find_layer(*layer)).transform(kdb.Trans(0, 100))


def insert(layer, *box):
    import klayout.db as kdb

    return lambda layout, top: top.shapes(layout.find_layer(*layer)).insert(kdb.Box(*box))


def remove_film(layout, top):
    top.shapes(layout.find_layer(*FILM)).clear()


def narrow_ground(layout, top):
    """Trim the grounds beyond 20 µm at the input pad."""
    import klayout.db as kdb

    index = layout.find_layer(*METAL)
    metal = kdb.Region(top.shapes(index))
    metal -= kdb.Region(kdb.Box(0, 81_000, 300_000, 400_000))
    top.shapes(index).clear()
    top.shapes(index).insert(metal)


@pytest.mark.parametrize(
    ("damage", "expected"),
    [
        (lambda layout, top: None, set()),
        (shift(METAL), {"electrode_line_geometry", "electrode_probe_pads"}),
        (shift(CORE), {"electrode_line_geometry"}),
        (remove_film, {"etched_film_coverage"}),
        (narrow_ground, {"electrode_probe_pads"}),
        (
            insert(METAL, 5_000_000, -20_000, 5_001_000, 20_000),
            {"electrode_line_geometry", "guides_clear_of_electrodes"},
        ),
    ],
    ids=[
        "intact",
        "metal_shifted",
        "guides_shifted",
        "film_missing",
        "narrow_pad",
        "signal_shorted",
    ],
)
def test_damaged_lines_fail_the_geometry_checks(built, damage, expected):
    import klayout.db as kdb

    ir, metadata, directory = built
    layout = kdb.Layout()
    layout.read(str(directory / "design.gds"))
    top = layout.top_cell()
    top.flatten(True)
    damage(layout, top)
    damaged = directory / "damaged.gds"
    layout.write(str(damaged))
    checks = verify_geometry(ir, metadata, damaged)
    assert {c.id for c in checks if c.status == "fail"} == expected


def test_modulation_evidence_must_match_the_pdk_in_use(built):
    ir = built[0]
    assert [c.status for c in verify_modulation(ir)] == ["pass"]
    line = "cpw_15_4"

    def altered(change):
        copy = ir.model_copy(deep=True)
        change(copy.technology)
        return [c.status for c in verify_modulation(copy)]

    def gap(t):
        t.electrodes[line].gap_um = 5.0

    def half_wave(t):
        t.electrodes[line].modulation.single_arm_vpi_length_v_cm = 4.0

    def film(t):
        t.cross_sections[t.electrodes[line].cross_section].thickness_um = 0.5

    assert [altered(c) for c in (gap, half_wave, film)] == [["fail"]] * 3


def test_drawn_access_path_has_the_simulated_length(built):
    ir = built[0]
    instance = next(i for i in ir.netlist.instances if i.voltage_control)
    line = PushPullLine(ir, instance)
    drawn = np.linalg.norm(np.diff(line.access_centerline(), axis=0), axis=1).sum()
    assert line.access_length() == pytest.approx(drawn, abs=2e-3)
    assert line.access_length() == pytest.approx(line_access_length(ir, line.electrodes), abs=1e-9)
