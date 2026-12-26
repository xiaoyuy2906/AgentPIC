"""Draw a modulator's cross-section from its PDK data, with the simulated light and field.

    uv run --group em python scripts/cross_section_figure.py ltoi300 cpw_22_6

Every size comes from the PDK; both views are to scale. Writes English and Chinese figures to
docs/images/.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Polygon, Rectangle

from agentpic.backends.modes import film_outlines
from agentpic.electro_optic import solve_modulator

ROOT = Path(__file__).resolve().parents[1]
SILICON, OXIDE, FILM, METAL = "#9aa3ad", "#e3edf5", "#5fa8a0", "#e0b040"
INK, LIGHT, FIELD = "#22303c", "Reds", "#1f4e9c"
TEXT = {
    "en": {
        "title": "Push-pull modulator on x-cut {film}: cross-section, to scale",
        "lithium_niobate": "lithium niobate",
        "lithium_tantalate": "lithium tantalate",
        "ground": "G (0 V)",
        "signal": "S (+V)",
        "oxide": "SiO₂",
        "silicon": "Si substrate",
        "film": "film (ridge + slab)",
        "guide": "guide {n}",
        "axes": "crystal axes",
        "beam": "Y: light travels\ntowards you",
        "shape": "ridge {ridge:g} nm on slab {slab:g} nm, walls {angle:g}°",
        "zoom": "Gap {n}: field along {sign}Z",
        "legend": "red: simulated light intensity   blue arrows: simulated applied field",
        "x": "across the chip (µm)",
        "y": "height (µm)",
    },
    "zh": {
        "title": "x 切{film}推挽调制器：横截面（按比例绘制）",
        "lithium_niobate": "铌酸锂",
        "lithium_tantalate": "钽酸锂",
        "ground": "G 地 (0 V)",
        "signal": "S 信号 (+V)",
        "oxide": "SiO₂ 二氧化硅",
        "silicon": "Si 硅衬底",
        "film": "薄膜（脊 + 平板层）",
        "guide": "光波导 {n}",
        "axes": "晶体轴",
        "beam": "Y：光朝你的方向传播",
        "shape": "脊 {ridge:g} nm + 平板层 {slab:g} nm，侧壁 {angle:g}°",
        "zoom": "间隙 {n}：电场沿 {sign}Z 方向",
        "legend": "红色：仿真的光强分布　　蓝色箭头：仿真的外加电场",
        "x": "芯片横向位置 (µm)",
        "y": "高度 (µm)",
    },
}


def structure(ax, line: dict, section: dict, limits: tuple) -> None:
    x0, x1, y0, y1 = limits
    centre = (line["signal_width_um"] + line["gap_um"]) / 2
    low, high = line["height_um"], line["height_um"] + line["thickness_um"]
    half, gap = line["signal_width_um"] / 2, line["gap_um"]
    ax.set(xlim=(x0, x1), ylim=(y0, y1), aspect="equal")
    top = line["upper_cladding_um"]
    ax.add_patch(Rectangle((x0, -line["lower_cladding_um"]), x1 - x0, 99, fc=OXIDE, lw=0))
    ax.add_patch(Rectangle((x0, top), x1 - x0, 99, fc="white", lw=0))
    ax.add_patch(Rectangle((x0, y0), x1 - x0, -line["lower_cladding_um"] - y0, fc=SILICON, lw=0))
    ax.axhline(top, color=INK, lw=0.6, zorder=0.9)
    for side in (-1, 1):
        for outline in film_outlines(section, 50):
            points = np.array(outline) + (side * centre, 0)
            ax.add_patch(Polygon(points, fc=FILM, ec=FILM, lw=0.4))
    width = line["ground_width_um"]
    for left, size in ((-half, 2 * half), (half + gap, width), (-half - gap - width, width)):
        ax.add_patch(Rectangle((left, low), size, high - low, fc=METAL, ec=INK, lw=0.6))


def size(ax, a, b, text, offset=(0, 0), **style) -> None:
    ax.annotate("", a, b, arrowprops={"arrowstyle": "<->", "color": INK, "lw": 0.9})
    middle = ((a[0] + b[0]) / 2 + offset[0], (a[1] + b[1]) / 2 + offset[1])
    ax.text(*middle, text, color=INK, **{"ha": "center", "va": "bottom", "fontsize": 9, **style})


def draw(line: dict, section: dict, solved: dict, words: dict, target: Path) -> None:
    centre = (line["signal_width_um"] + line["gap_um"]) / 2
    half, gap = line["signal_width_um"] / 2, line["gap_um"]
    low, high = line["height_um"], line["height_um"] + line["thickness_um"]
    top, box = line["upper_cladding_um"], line["lower_cladding_um"]
    figure = plt.figure(figsize=(14, 8.2), dpi=160)
    grid = figure.add_gridspec(2, 2, height_ratios=(1.0, 1.05), hspace=0.2, wspace=0.12)
    reach = half + gap + 14
    whole = figure.add_subplot(grid[0, :])
    structure(whole, line, section, (-reach, reach, -box - 2.2, top + 4.6))
    named = {"color": INK, "ha": "center", "va": "center", "fontsize": 11}
    above = top + 0.9
    for x, key in ((0, "signal"), (-reach + 7, "ground"), (reach - 7, "ground")):
        whole.annotate(
            words[key],
            (x, high),
            (x, above + 0.4),
            weight="bold",
            arrowprops={"arrowstyle": "-", "color": INK, "lw": 0.7},
            **named,
        )
    for n, side in ((1, -1), (2, 1)):
        whole.annotate(
            words["guide"].format(n=n),
            (side * centre, section["thickness_um"]),
            (side * centre, above + 1.8),
            color="#b02a2a",
            ha="center",
            fontsize=11,
            arrowprops={"arrowstyle": "->", "color": "#b02a2a", "lw": 1.0},
        )
    whole.text(0, -box / 2, words["oxide"], **named)
    whole.text(0, -box - 1.1, words["silicon"], **named)
    whole.annotate(
        words["film"],
        (centre + 2.6, 0.06),
        (centre + 4, -2.2),
        color=INK,
        fontsize=10,
        arrowprops={"arrowstyle": "->", "color": INK, "lw": 0.8},
        va="center",
    )
    size(whole, (-half, -0.7), (half, -0.7), f"{2 * half:g} µm", (0, -0.25), va="top")
    for side in (-1, 1):
        size(
            whole,
            (side * half, -0.7),
            (side * (half + gap), -0.7),
            f"{gap:g} µm",
            (0, -0.25),
            va="top",
        )
    size(
        whole,
        (-reach + 1.5, -box),
        (-reach + 1.5, 0),
        f"{box:g} µm",
        (0.4, 0),
        ha="left",
        va="center",
    )
    whole.set(xlabel=words["x"], ylabel=words["y"])
    whole.set_yticks([-box, 0, top])

    # Crystal axes: x-cut means X is the film normal; Z lies in plane across the guides.
    ox, oy, arm = -reach + 0.2 * reach, -box + 0.7, 1.8
    for dx, dy, name in ((arm, 0, "Z"), (0, arm, "X")):
        whole.annotate(
            "",
            (ox + dx, oy + dy),
            (ox, oy),
            arrowprops={"arrowstyle": "-|>", "color": INK, "lw": 1.6},
        )
        whole.text(ox + 1.25 * dx, oy + 1.25 * dy, name, weight="bold", **named)
    whole.plot(ox, oy, "o", ms=9, mfc="white", mec=INK, zorder=5)
    whole.plot(ox, oy, "o", ms=3, color=INK, zorder=6)
    whole.text(ox + 4.4, oy, words["beam"], color=INK, fontsize=9, va="center")

    mode, static = solved["mode"], solved["static"]
    mx = (np.asarray(mode.mesh.x)[1:] + np.asarray(mode.mesh.x)[:-1]) / 2
    my = np.asarray(mode.mesh.y)[: mode.Ex.shape[1]]
    light = np.abs(mode.Ex) ** 2
    light = light / light.max()
    sx = (static["x"][1:] + static["x"][:-1]) / 2
    sy = (static["y"][1:] + static["y"][:-1]) / 2
    for column, side in ((0, -1), (1, 1)):
        ax = figure.add_subplot(grid[1, column])
        span = gap / 2 + 1.3
        bottom, ceiling = -1.0, max(high + 0.35, top + 0.25)
        structure(ax, line, section, (side * centre - span, side * centre + span, bottom, ceiling))
        px = side * centre + mx[: light.shape[0]]
        ax.contourf(px, my, light.T, levels=np.linspace(0.08, 1, 12), cmap=LIGHT, alpha=0.72)
        ax.contour(px, my, light.T, levels=[0.1, 0.5], colors="#8c1d1d", linewidths=0.8)
        for outline in film_outlines(section, 50):
            points = np.array(outline) + (side * centre, 0)
            ax.add_patch(Polygon(points, fc="none", ec=INK, lw=0.7, zorder=3))
        # The line is symmetric, so the solver covers x > 0; Ex is odd and Ey even across it.
        gx = np.linspace(-gap / 2 + 0.3, gap / 2 - 0.3, 11)
        gy = np.arange(bottom + 0.22, ceiling - 0.1, 0.3)
        i, j = np.searchsorted(sx, centre + gx), np.searchsorted(sy, gy)
        ex, ey = (static[k][np.ix_(i, j)].T for k in ("ex", "ey"))
        norm = np.hypot(ex, ey)
        shown = np.sqrt(norm / norm.max()) / norm
        X, Y = np.meshgrid(side * (centre + gx), gy)
        ax.quiver(
            X,
            Y,
            side * ex * shown,
            ey * shown,
            color=FIELD,
            pivot="mid",
            scale=17,
            width=0.0042,
            zorder=4,
        )
        ax.set_title(
            words["zoom"].format(n=1 if side < 0 else 2, sign="−" if side < 0 else "+"),
            fontsize=12,
            color=INK,
        )
        ax.set_xlabel(words["x"])
        at = side * centre
        w, t, slab = section["width_um"], section["thickness_um"], section["slab_thickness_um"]
        size(
            ax,
            (at - w / 2, t + 0.1),
            (at + w / 2, t + 0.1),
            f"{w:g} µm",
            (0, 0.03),
            zorder=6,
            bbox={"fc": "white", "ec": "none", "alpha": 0.75, "pad": 0.8},
        )
        ax.text(
            at,
            -0.86,
            words["shape"].format(
                ridge=round((t - slab) * 1e3),
                slab=round(slab * 1e3),
                angle=section["sidewall_angle_deg"],
            ),
            ha="center",
            fontsize=9,
            color=INK,
            zorder=6,
            bbox={"fc": "white", "ec": "none", "alpha": 0.8, "pad": 1.2},
        )
        names = ("ground", "signal") if side < 0 else ("signal", "ground")
        for edge, key in zip((-1, 1), names, strict=True):
            ax.text(
                at + edge * (gap / 2 + 0.65),
                (low + high) / 2,
                words[key][0],
                ha="center",
                va="center",
                weight="bold",
                fontsize=13,
                color=INK,
            )
    figure.suptitle(
        words["title"].format(film=words[section["core_material"]]), fontsize=15, color=INK, y=0.955
    )
    figure.text(0.5, 0.045, words["legend"], ha="center", fontsize=11, color=INK)
    figure.savefig(target, bbox_inches="tight", facecolor="white")
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdk")
    parser.add_argument("electrodes")
    args = parser.parse_args()
    pdk = json.loads((ROOT / "pdks" / f"{args.pdk}.json").read_text())
    line = pdk["electrodes"][args.electrodes]
    section = pdk["cross_sections"][line["cross_section"]]
    solved = solve_modulator(pdk, line, optical_grid_um=0.035)
    # Later fonts supply the glyphs that the first one lacks.
    plt.rcParams["font.family"] = ["DejaVu Sans", "PingFang SC", "Heiti TC", "Noto Sans CJK SC"]
    for language, words in TEXT.items():
        target = ROOT / "docs/images" / f"cross-section-{args.pdk}.{language}.png"
        draw(line, section, solved, words, target)
        print(target.relative_to(ROOT))


if __name__ == "__main__":
    main()
