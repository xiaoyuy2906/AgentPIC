"""FDTDX adapter: effective index from time-domain propagation phase.

Only FDTDX's FDTD time stepping, a uniform plane source and a phasor detector are used. Its
mode sources, mode detectors and mode solver are backed by tidy3d, which AgentPIC never calls.

A continuous wave is launched into a straight guide. After the field settles, the field on
each cross-section inside a detector box is projected onto the field of the last
cross-section. The projection phase advances by β per unit length; radiation and reflections
only perturb it, and the fit residual and amplitude spread report how much.

The core is AgentPIC's own static-material object. It gives FDTDX's sub-pixel smoothing the exact
fraction of every cell that the core covers, so faces and sloped walls need not follow the grid.
Smoothing uses the diagonal of the averaged tensor: exact in direction for faces along the grid,
an approximation in cells cut by a sloped wall.
"""

from __future__ import annotations

import functools
import math
import time
from functools import cache

import numpy as np

C = 299792458.0
MARGIN_UM = 1.3  # cladding between the core and the absorber on every side
SLAB_CELLS = 8  # a slab is invariant along y: a few periodic cells stand for infinite width


def frame(
    width_um: float | None, thickness_um: float, sidewall_angle_deg: float, grid_um: float
) -> dict:
    """Cell counts of the domain (absorber excluded) and of the source, across the guide.

    Runs that share a frame differ only in their materials and core shape. The domain has as
    many cells as the core, to the nearest one, plus whole cells of cladding: a core that is a
    whole number of cells wide then has its faces on cell faces at every grid, so its error
    shrinks regularly with the grid. The source is the largest rectangle of whole cells inside
    the core with the parity of the domain, so that both share one centre.
    """

    def inside(size_um: float, domain: int) -> int:
        cells = math.floor(size_um / grid_um + 1e-9)
        return max(cells - (domain - cells) % 2, 2 - domain % 2)

    margin = 2 * round(MARGIN_UM / grid_um)
    z = round(thickness_um / grid_um) + margin
    if width_um is None:
        y = source_y = SLAB_CELLS
    else:
        y = round(width_um / grid_um) + margin
        lean = abs(thickness_um / math.tan(math.radians(sidewall_angle_deg)))
        source_y = inside(width_um - lean, y)
    return {"y": y, "z": z, "source_y": source_y, "source_z": inside(thickness_um, z)}


def core_fill(
    width_um: float | None,
    thickness_um: float,
    sidewall_angle_deg: float,
    grid_um: float,
    cells: tuple[int, int],
) -> np.ndarray:
    """Exact fraction of each (y, z) cell inside a trapezoid centred in the grid.

    `width_um` is the width at half height; below 90° the core narrows upward.
    """
    y, z = ((np.arange(n + 1) - n / 2) * grid_um for n in cells)
    half = thickness_um / 2
    low, high = np.clip(z[:-1], -half, half), np.clip(z[1:], -half, half)
    if width_um is None:
        return np.tile((high - low) / grid_um, (cells[0], 1))
    slope = -1 / math.tan(math.radians(sidewall_angle_deg))
    if width_um / 2 <= abs(slope) * half:
        raise ValueError("The sidewalls meet inside the core")
    # Half width of the core at the lower and upper end of each row of cells.
    start, end = width_um / 2 + slope * low, width_um / 2 + slope * high
    reach = np.abs(y)[:, None]

    def primitive(t: np.ndarray) -> np.ndarray:
        """∫₀ᵗ min(|y|, s) ds"""
        return np.where(t < reach, t**2 / 2, reach * t - reach**2 / 2)

    if abs(slope) * grid_um < 1e-9:
        covered = np.minimum(reach, start) * (high - low)
    else:
        covered = (primitive(end) - primitive(start)) / slope
    # Area between y = 0 and each grid line, signed; differences give the area of each cell.
    return np.clip(np.diff(np.sign(y)[:, None] * covered, axis=0) / grid_um**2, 0.0, 1.0)


@cache
def _core_class():
    """The core as an FDTDX object; built on first use because FDTDX is optional."""
    import jax.numpy as jnp
    from fdtdx.core.jax.pytrees import autoinit, frozen_field
    from fdtdx.materials import compute_ordered_names
    from fdtdx.objects.static_material.static import StaticMultiMaterialObject

    @autoinit
    class FilledCore(StaticMultiMaterialObject):
        # Fill fraction of each (y, z) cell of the whole cross-section, absorber included.
        fill: np.ndarray = frozen_field()

        def get_fill_fraction_for_shape(self):
            return jnp.broadcast_to(jnp.asarray(self.fill)[None], self.grid_shape)

        def get_voxel_mask_for_shape(self):
            return self.get_fill_fraction_for_shape() >= 0.5

        def get_material_mapping(self):
            index = compute_ordered_names(self.materials).index("core")
            return jnp.full(self.grid_shape, index, dtype=jnp.int32)

    return FilledCore


def single_precision(solve):
    """Run in 32-bit JAX: FDTDX mixes types when the circuit backend has switched on 64 bits."""

    @functools.wraps(solve)
    def scoped(*args, **kwargs):
        import jax

        with jax.enable_x64(False):
            return solve(*args, **kwargs)

    return scoped


@single_precision
def propagation_index(
    wavelength_um: float,
    core_index: float,
    cladding_index: float,
    width_um: float | None,
    thickness_um: float,
    grid_um: float,
    *,
    sidewall_angle_deg: float = 90.0,
    cells: dict | None = None,
    length_um: float = 14.0,
    pml_cells: int = 12,
) -> dict:
    """Effective index of a channel guide, or of a slab when `width_um` is None.

    `width_um` is the width at half height. `cells` is the `frame` to use, by default the
    guide's own; pass one frame to several guides to compare them in the same domain.
    `length_um` is the length of guide simulated: longer leaves less source radiation in the
    detector, which biases the index by an amount that no finer grid removes.
    """
    import fdtdx
    import jax
    import jax.numpy as jnp

    slab = width_um is None
    # Source and detector stop 0.5 µm short of the absorbers, with 3 µm between them.
    span_um = length_um - 4.0
    um = 1e-6
    grid = grid_um * um
    wavelength = wavelength_um * um
    cells = cells or frame(width_um, thickness_um, sidewall_angle_deg, grid_um)
    # The absorber adds cells on both sides, except along the periodic axis of a slab.
    outer = (cells["y"] + (0 if slab else 2 * pml_cells), cells["z"] + 2 * pml_cells)
    pad = 2 * pml_cells * grid
    period = wavelength / C
    # Wait for the wave to cross the domain (group index well below 2.5) and settle, then
    # accumulate the phasor over a whole number of periods.
    start = length_um * um * 2.5 / C + 6 * period
    config = fdtdx.SimulationConfig(
        time=start + 12 * period,
        grid=fdtdx.UniformGrid(spacing=grid),
        dtype=jnp.float32,
        courant_factor=0.99,
    )
    volume = fdtdx.SimulationVolume(
        partial_real_shape=(length_um * um + pad, None, None),
        partial_grid_shape=(None, *outer),
        material=fdtdx.Material(permittivity=cladding_index**2),
    )
    boundary = fdtdx.BoundaryConfig.from_uniform_bound(
        thickness=pml_cells,
        boundary_type="pml",
        override_types={"min_y": "periodic", "max_y": "periodic"} if slab else None,
    )
    boundaries, constraints = fdtdx.boundary_objects_from_config(boundary, volume)
    core = _core_class()(
        name="core",
        partial_grid_shape=(None, *outer),
        materials={
            "cladding": fdtdx.Material(permittivity=cladding_index**2),
            "core": fdtdx.Material(permittivity=core_index**2),
        },
        subpixel_smoothing=True,
        fill=core_fill(width_um, thickness_um, sidewall_angle_deg, grid_um, outer),
    )
    source = fdtdx.UniformPlaneSource(
        name="source",
        partial_grid_shape=(1, cells["source_y"], cells["source_z"]),
        fixed_E_polarization_vector=(0, 1, 0),
        wave_character=fdtdx.WaveCharacter(wavelength=wavelength),
        direction="+",
    )
    detector = fdtdx.PhasorDetector(
        name="field",
        partial_real_shape=(span_um * um, None, None),
        partial_grid_shape=(None, cells["y"], cells["z"]),
        wave_characters=(fdtdx.WaveCharacter(wavelength=wavelength),),
        components=("Ey",),
        switch=fdtdx.OnOffSwitch(start_time=start),
    )
    constraints += [
        core.place_at_center(volume, axes=(1, 2)),
        source.place_at_center(volume, axes=(1, 2)),
        source.place_relative_to(
            volume, axes=0, own_positions=0, other_positions=0, margins=-(length_um / 2 - 0.5) * um
        ),
        detector.place_at_center(volume, axes=(1, 2)),
        detector.place_relative_to(
            volume,
            axes=0,
            own_positions=0,
            other_positions=0,
            margins=((length_um - span_um) / 2 - 0.5) * um,
        ),
    ]
    key = jax.random.PRNGKey(0)
    objects, arrays, params, config, _ = fdtdx.place_objects(
        object_list=[volume, core, source, detector, *boundaries.values()],
        config=config,
        constraints=constraints,
        key=key,
    )
    arrays, objects, _ = fdtdx.apply_params(arrays, objects, params, key)
    tick = time.perf_counter()
    _, arrays = fdtdx.run_fdtd(arrays=arrays, objects=objects, config=config, key=key)
    phasor = np.asarray(arrays.detector_states["field"]["phasor"])
    elapsed = time.perf_counter() - tick
    field = phasor.reshape(phasor.shape[-3:])
    overlaps = np.array([np.vdot(field[-1], plane) for plane in field])
    x = np.arange(len(overlaps)) * grid_um
    phase = np.unwrap(np.angle(overlaps))
    slope, intercept = np.polyfit(x, phase, 1)
    amplitude = np.abs(overlaps)
    return {
        "wavelength_um": wavelength_um,
        "grid_um": grid_um,
        "length_um": length_um,
        "core_index": core_index,
        "cladding_index": cladding_index,
        "effective_index": float(abs(slope) * wavelength_um / (2 * math.pi)),
        "phase_residual_rad": float(np.max(np.abs(phase - (slope * x + intercept)))),
        "amplitude_spread": float(np.ptp(amplitude) / np.mean(amplitude)),
        "cross_sections_fitted": int(len(overlaps)),
        "time_steps": int(config.time_steps_total),
        "elapsed_seconds": elapsed,
    }
