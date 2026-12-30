"""Write a planar shape as GDS, read the file back and measure it. The core judges the numbers."""

from __future__ import annotations

from pathlib import Path

CORE, PIN = (1, 0), (1, 10)
STUB_UM = 1.0  # straight guide drawn beyond the simulated region


def shape_layout(goal: dict, strips: list[dict], outline_um: list, directory: str) -> dict:
    """`strips` are redrawn from the parameters; `outline_um` is what was simulated."""
    import klayout.db as kdb

    from agentpic.evaluate_shape import drawn

    def region(polygons) -> kdb.Region:
        found = kdb.Region()
        for points in polygons:
            found.insert(
                kdb.Polygon([kdb.Point(round(x * 1e3), round(y * 1e3)) for x, y in points])
            )
        return found.merged()

    half_x, half_y = (round(1e3 * (v / 2 + STUB_UM)) for v in goal["region_um"])
    frame = kdb.Region(kdb.Box(-half_x, -half_y, half_x, half_y))
    polygons, problems = drawn(goal, strips)

    layout = kdb.Layout()
    layout.dbu = 0.001
    cell = layout.create_cell(goal["name"])
    cell.shapes(layout.layer(*CORE)).insert(region(polygons) & frame)
    ports = [("in", goal["input"])] + [(f"out{i}", p) for i, p in enumerate(goal["outputs"])]
    boxes = {}
    for name, port in ports:
        low, high = (round(1e3 * (port["centre_um"] + s * port["width_um"] / 2)) for s in (-1, 1))
        across = port["side"] in ("south", "north")
        edge = half_y if across else half_x
        near, far = (-edge, 10 - edge) if port["side"] in ("west", "south") else (edge - 10, edge)
        box = kdb.Box(low, near, high, far) if across else kdb.Box(near, low, far, high)
        boxes[name] = (box, across)
        pins = cell.shapes(layout.layer(*PIN))
        pins.insert(box)
        pins.insert(kdb.Text(name, kdb.Trans(box.center() - kdb.Point())))
    file = Path(directory) / "design.gds"
    layout.write(str(file))

    # Everything below is measured on the file, not on what was meant to be written.
    written = kdb.Layout()
    written.read(str(file))
    top = written.top_cell()
    core = kdb.Region(top.begin_shapes_rec(written.layer(*CORE))).merged()
    minimum = round(goal["minimum_feature_um"] * 1000)

    def width_at(box: kdb.Box, across: bool) -> float:
        """Width of the drawn guide in a thin slice across the whole edge of the chip."""
        slab = (
            kdb.Box(box.left - minimum, box.bottom, box.right + minimum, box.top)
            if across
            else kdb.Box(box.left, box.bottom - minimum, box.right, box.top + minimum)
        )
        cut = (core & kdb.Region(slab)).bbox()
        return (cut.width() if across else cut.height()) / 1000

    paths = [
        "M"
        + "L".join(f"{p.x / 1000:g} {-p.y / 1000:g}" for p in polygon.each_point_hull())
        + "Z"
        + "".join(
            "M"
            + "L".join(f"{p.x / 1000:g} {-p.y / 1000:g}" for p in polygon.each_point_hole(h))
            + "Z"
            for h in range(polygon.holes())
        )
        for polygon in core.each()
    ]
    x, y = half_x / 1000, half_y / 1000
    (Path(directory) / "layout.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-x} {-y} {2 * x} {2 * y}">'
        f'<path d="{"".join(paths)}" fill="#257de0" fill-rule="evenodd"/></svg>\n'
    )
    return {
        "drawing_problems": problems,
        "difference_um2": (core ^ (region(outline_um) & frame)).area() / 1e6,
        "width_violations": core.width_check(minimum, ignore_angle=60).count(),
        "space_violations": core.space_check(minimum, ignore_angle=60).count(),
        "pieces": core.count(),
        "size_um": [2 * x, 2 * y],
        "port_widths_um": {name: width_at(*box) for name, box in boxes.items()},
    }
