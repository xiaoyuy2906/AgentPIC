"""Geometry of the push-pull line cell: two guides in the opposite gaps of one coplanar line.

The cell's own axis is x, with the line centred on y = 0 and ports o1 (lower) and o2 (upper) at
x = 0. Going right: the guides fan out to the pad's gaps, follow the pad, follow its taper down
to the uniform line, and mirror this at the other end. Along the pads and tapers the signal
conductor and the gaps keep one ratio, and each guide stays at the middle of its gap.
"""

from __future__ import annotations

import numpy as np
from scipy.integrate import quad

from agentpic.ir import EngineeringIR
from agentpic.pdk import component

# Points per curved section. Chords stay within about 1 nm of the curve, and every outline stays
# far below the 4095 vertices that fit in a classic GDS record.
SAMPLES = 200


def raised_cosine(start: float, end: float, samples: int = SAMPLES) -> np.ndarray:
    return start + (end - start) * (1 - np.cos(np.linspace(0, np.pi, samples + 1))) / 2


class PushPullLine:
    """Positions along the cell of one instance, from the PDK's cell settings and electrodes."""

    def __init__(self, ir: EngineeringIR, instance):
        cell = component(ir, "electro_optic_line").cell
        self.settings = cell.settings
        self.electrodes = ir.technology.electrodes[instance.voltage_control.electrodes]
        self.access = ir.technology.cross_sections[cell.cross_section]
        self.guide = ir.technology.cross_sections[self.electrodes.cross_section]
        e, s = self.electrodes, cell.settings
        self.active_length = instance.length_um
        self.offset = (e.signal_width_um + e.gap_um) / 2
        self.pad_offset = self.offset * s["pad_signal_um"] / e.signal_width_um
        self.pad_start = s["fan_out_um"]
        self.active_start = self.pad_start + s["pad_straight_um"] + s["pad_taper_um"]
        self.length = self.active_length + 2 * self.active_start
        half = e.signal_width_um / 2 + e.gap_um
        self.ground_edge = half + e.ground_width_um
        # A probe needs a wide ground at the pad even where the line's own ground is narrow.
        self.pad_ground_edge = max(
            self.ground_edge, half * s["pad_signal_um"] / e.signal_width_um + s["pad_ground_um"]
        )

    def access_centerline(self) -> np.ndarray:
        """Centre of the upper guide from its port to the start of the uniform line."""
        s = self.settings
        fan = np.column_stack(
            [
                np.linspace(0, self.pad_start, SAMPLES + 1),
                raised_cosine(s["port_pitch_um"] / 2, self.pad_offset),
            ]
        )
        taper = np.column_stack(
            [
                np.linspace(self.active_start - s["pad_taper_um"], self.active_start, SAMPLES + 1),
                raised_cosine(self.pad_offset, self.offset),
            ]
        )
        return np.vstack([fan, taper])

    def centerline(self) -> np.ndarray:
        left = self.access_centerline()
        return np.vstack([left, np.column_stack([self.length - left[::-1, 0], left[::-1, 1]])])

    def access_length(self) -> float:
        """Path length of one guide from a port to the uniform line, of the exact curve.

        The drawn polyline is shorter by at most 2 nm.
        """
        s = self.settings

        def step(height: float, length: float) -> float:
            def element(x: float) -> float:
                return np.hypot(1, np.pi * height / (2 * length) * np.sin(np.pi * x / length))

            return quad(element, 0, length, epsabs=1e-12, epsrel=1e-13)[0]

        return float(
            step(self.pad_offset - s["port_pitch_um"] / 2, s["fan_out_um"])
            + s["pad_straight_um"]
            + step(self.pad_offset - self.offset, s["pad_taper_um"])
        )

    def guide_widths(self, x: np.ndarray) -> np.ndarray:
        """Core width along the cell: widened over the last part of each pad taper."""
        narrow, wide = self.access.width_um, self.guide.width_um
        from_end = np.minimum(x, self.length - x)
        begin = self.active_start - self.settings["width_taper_um"]
        fraction = np.clip((from_end - begin) / self.settings["width_taper_um"], 0, 1)
        return narrow + (wide - narrow) * fraction

    def conductors(self) -> dict[str, np.ndarray]:
        """Outlines of the signal conductor and the two grounds, pads included."""
        e = self.electrodes
        path = self.centerline()
        path = path[(path[:, 0] >= self.pad_start) & (path[:, 0] <= self.length - self.pad_start)]
        x, centre = path[:, 0], path[:, 1]
        signal = centre * e.signal_width_um / (2 * self.offset)
        ground = centre * (e.signal_width_um / 2 + e.gap_um) / self.offset
        from_end = np.minimum(x, self.length - x)
        taper = self.settings["pad_taper_um"]
        turn = np.pi * np.clip((self.active_start - from_end) / taper, 0, 1)
        widening = self.pad_ground_edge - self.ground_edge
        outer = self.ground_edge + widening * (1 - np.cos(turn)) / 2

        def band(low, high) -> np.ndarray:
            return np.vstack([np.column_stack([x, low]), np.column_stack([x, high])[::-1]])

        return {
            "signal": band(-signal, signal),
            "upper_ground": band(ground, outer),
            "lower_ground": band(-outer, -ground),
        }


def ribbon(points: np.ndarray, widths) -> np.ndarray:
    """Outline of a path with the given full width at each point."""
    keep = np.concatenate([[True], np.linalg.norm(np.diff(points, axis=0), axis=1) > 1e-9])
    points = points[keep]
    widths = np.broadcast_to(widths, len(keep))[keep]
    tangent = np.gradient(points, axis=0)
    # Both ends leave along the cell axis, so the end faces are exactly vertical.
    tangent[0] = tangent[-1] = (1.0, 0.0)
    tangent /= np.linalg.norm(tangent, axis=1)[:, None]
    normal = np.column_stack([-tangent[:, 1], tangent[:, 0]]) * widths[:, None] / 2
    return np.vstack([points - normal, (points + normal)[::-1]])
