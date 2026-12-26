"""Run a foundry KLayout DRC runset (.lydrc) on a GDS and list the violations.

    uv run python scripts/drc.py LN_CORE_lnoi400.lydrc runs/<run>/design.gds

A layout without a die outline is centred in the smallest supported Luxtelligence die first;
otherwise every shape would be reported as outside the chip. The runset is not in this
repository: request it from the foundry. Writes drc.lyrdb and drc.gds next to the GDS.
"""

from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import klayout.db as kdb
import klayout.rdb as rdb

DIE_SIDES_UM = (5050.0, 10100.0, 20200.0)
EXCLUSION_UM = 50.0
INNER, OUTER = (6, 0), (6, 1)
APP = "/Applications/klayout.app/Contents/MacOS/klayout"


def batch_script(runset: Path) -> str:
    """The runset's own rules, reading and writing files instead of the open KLayout window."""
    text = html.unescape(re.search(r"<text>(.*)</text>", runset.read_text("utf-8"), re.S)[1])
    text, found = re.subn(
        r'^report\(("[^"]*")\)', r"source($gds)\nreport(\1, $out)", text, flags=re.M
    )
    if found != 1:
        raise SystemExit(f"{runset} has no single report() line to redirect")
    return text


def framed(source: Path, target: Path) -> str:
    layout = kdb.Layout()
    layout.read(str(source))
    top = layout.top_cell()
    outline = layout.find_layer(*OUTER)
    if outline is not None and not top.bbox_per_layer(outline).empty():
        layout.write(str(target))
        return "die outline of the layout itself"
    box = top.dbbox()
    sides = []
    for size in (box.width(), box.height()):
        fitting = [s for s in DIE_SIDES_UM if s - 2 * EXCLUSION_UM >= size]
        if not fitting:
            raise SystemExit(f"The layout is {size:.0f} µm long and fits no supported die")
        sides.append(fitting[0])
    die = layout.create_cell("DIE")
    centre = kdb.DTrans(-box.center().x, -box.center().y)
    die.insert(kdb.DCellInstArray(top.cell_index(), centre))
    for layer, margin in ((INNER, EXCLUSION_UM), (OUTER, 0.0)):
        x, y = (s / 2 - margin for s in sides)
        die.shapes(layout.layer(*layer)).insert(kdb.DBox(-x, -y, x, y))
    layout.write(str(target))
    return f"added a {sides[0]:.0f} × {sides[1]:.0f} µm die outline"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("runset", type=Path)
    parser.add_argument("gds", type=Path)
    args = parser.parse_args()
    klayout = os.environ.get("KLAYOUT") or shutil.which("klayout") or APP
    checked, report = args.gds.with_name("drc.gds"), args.gds.with_name("drc.lyrdb")
    report.unlink(missing_ok=True)
    print(framed(args.gds, checked))
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "runset.drc"
        script.write_text(batch_script(args.runset), "utf-8")
        command = [klayout, "-b", "-r", str(script), "-rd", f"gds={checked.resolve()}"]
        done = subprocess.run(
            [*command, "-rd", f"out={report.resolve()}"], capture_output=True, text=True
        )
    if done.returncode or not report.exists():
        raise SystemExit(f"KLayout failed:\n{done.stdout}{done.stderr}")
    found = rdb.ReportDatabase("drc")
    found.load(str(report))
    rules = [(c.name(), c.num_items()) for c in found.each_category()]
    for name, count in rules:
        print(f"{'FAIL' if count else 'pass'} {count:5d}  {name}")
    failed = sum(1 for _, count in rules if count)
    print(f"{len(rules)} rules, {failed} violated; markers in {report}")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
