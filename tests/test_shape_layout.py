"""The file of a searched shape is measured after writing; damage must show in the numbers."""

import json
from pathlib import Path

import pytest

from agentpic.backends.shape_layout import shape_layout
from agentpic.evaluate_shape import drawn
from agentpic.optimize_line import core

ROOT = Path(__file__).parents[1]


def device(name):
    file = ROOT / "goals" / name
    goal = core("shape-goal", file)
    (start,) = core("shape-candidates", file, json.dumps([goal["start"]]))
    return goal, start["strips"], drawn(goal, start["strips"])[0]


@pytest.mark.parametrize("name", ["soi_crossing.json", "soi_1x2.json"])
def test_the_file_is_the_simulated_shape_with_its_ports(name, tmp_path):
    import klayout.db as kdb

    goal, strips, outline = device(name)
    measured = shape_layout(goal, strips, outline, str(tmp_path))
    assert measured["difference_um2"] == 0 and measured["pieces"] == 1
    assert measured["width_violations"] == measured["space_violations"] == 0
    # The grid is 1 nm; the core allows 2 nm.
    assert all(w == pytest.approx(0.5, abs=0.002) for w in measured["port_widths_um"].values())
    assert len(measured["port_widths_um"]) == 1 + len(goal["outputs"])
    layout = kdb.Layout()
    layout.read(str(tmp_path / "design.gds"))
    texts = layout.top_cell().shapes(layout.layer(1, 10)).each(kdb.Shapes.STexts)
    assert {t.text_string for t in texts} == set(measured["port_widths_um"])
    assert (tmp_path / "layout.svg").read_text().startswith("<svg")


def test_another_shape_than_the_simulated_one_is_measured_as_different(tmp_path):
    goal, strips, outline = device("soi_crossing.json")
    strips[0]["stations"][1]["width_um"] += 0.05
    assert shape_layout(goal, strips, outline, str(tmp_path))["difference_um2"] > 0.001


def test_a_missing_output_is_measured(tmp_path):
    goal, strips, outline = device("soi_1x2.json")
    lost = [s for s in strips if all(p["centre_um"] >= 0 for p in s["stations"])]
    measured = shape_layout(goal, lost, outline, str(tmp_path))
    assert measured["pieces"] > 1 and measured["difference_um2"] > 0.1
