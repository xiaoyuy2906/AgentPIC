"""FDTDX adapter for planar devices: light into the mode of the output guide.

A pulse enters through the input guide. The fields that leave are compared, wavelength by
wavelength, with those of the bare input guide in the same domain and on the same grid, so the
source and most of the grid error cancel. As in `fdtd`, only FDTDX's time stepping, a uniform
plane source and phasor detectors are used.
"""

from __future__ import annotations

import math
import time
from functools import cache

import numpy as np

from agentpic.backends.fdtd import C, single_precision

ABSORBER_CELLS = 10
CLADDING_UM = 0.66  # above and below the core, and beside the region
LEAD_UM = 0.7  # from the region to the source and the detector
GROUP_INDEX_BOUND = 4.4


def coverage(outlines: list, x: np.ndarray, y: np.ndarray, cell: float, samples: int = 8):
    """Fraction of each cell centred at (x, y) inside the union of polygons."""
    offsets = ((np.arange(samples) + 0.5) / samples - 0.5) * cell
    px, py = (x[:, None] + offsets).ravel(), (y[:, None] + offsets).ravel()
    covered = np.zeros((len(px), len(py)), dtype=bool)
    for outline in outlines:
        corners = np.asarray(outline, dtype=float)
        inside = np.zeros_like(covered)
        for (ax, ay), (bx, by) in zip(corners, np.roll(corners, -1, axis=0), strict=True):
            if ax == bx:
                continue
            column = (px >= min(ax, bx)) & (px < max(ax, bx))
            edge = ay + (by - ay) * (px[column] - ax) / (bx - ax)
            inside[column] ^= py[None, :] < edge[:, None]
        covered |= inside
    return covered.reshape(len(x), samples, len(y), samples).mean(axis=(1, 3))


@cache
def _layer_class():
    import jax.numpy as jnp
    from fdtdx.core.jax.pytrees import autoinit, frozen_field
    from fdtdx.materials import compute_ordered_names
    from fdtdx.objects.static_material.static import StaticMultiMaterialObject

    @autoinit
    class Layer(StaticMultiMaterialObject):
        # Fill fraction of every cell of the full domain; mirror planes keep the upper part.
        fill: np.ndarray = frozen_field()

        def get_fill_fraction_for_shape(self):
            x, y, z = self.grid_shape
            return jnp.asarray(self.fill[-x:, -y:, -z:])

        def get_voxel_mask_for_shape(self):
            return self.get_fill_fraction_for_shape() >= 0.5

        def get_material_mapping(self):
            index = compute_ordered_names(self.materials).index("core")
            return jnp.full(self.grid_shape, index, dtype=jnp.int32)

    return Layer


@single_precision
def output_field(
    outlines: list,
    *,
    core_index: float,
    cladding_index: float,
    thickness_um: float,
    input_width_um: float,
    input_centre_um: float = 0.0,
    region_um: tuple[float, float],
    wavelengths_um: list[float],
    layers: int,
) -> dict:
    """Phasors of Ey, Ez, Hy, Hz behind the region. `layers` (even) cells span the core."""
    import fdtdx
    import jax
    import jax.numpy as jnp

    if layers % 2:
        raise ValueError("An even number of cells must span the core")
    um, cell = 1e-6, thickness_um / layers
    half = (
        region_um[0] / 2 + LEAD_UM + 0.4,
        region_um[1] / 2 + 0.4,
        thickness_um / 2 + CLADDING_UM,
    )
    count = [2 * (round(h / cell) + ABSORBER_CELLS) for h in half]
    x, y, z = ((np.arange(n) - n / 2 + 0.5) * cell for n in count)
    in_core = np.clip((thickness_um / 2 - np.abs(z)) / cell + 0.5, 0, 1)
    fill = (coverage(outlines, x, y, cell)[:, :, None] * in_core).astype(np.float32)

    middle = fdtdx.WaveCharacter(wavelength=float(np.mean(wavelengths_um)) * um)
    spread = fdtdx.WaveCharacter(frequency=middle.get_frequency() / 20)
    pulse = 12 / (2 * math.pi * spread.get_frequency())
    span = round((region_um[0] / 2 + LEAD_UM) / cell)
    travel = 2 * span * cell * um * GROUP_INDEX_BOUND / C
    config = fdtdx.SimulationConfig(
        time=pulse + travel + 60e-15,
        grid=fdtdx.UniformGrid(spacing=cell * um),
        dtype=jnp.float32,
        courant_factor=0.99,
        # Ey is even about the middle of the layer. A mirror plane at y = 0 is not used even for
        # symmetric devices: FDTDX puts a conducting wall there, where Ey is largest, and on a
        # 55 nm grid that raised a 1x2 device's loss from 0.19 to 0.92 dB.
        symmetry=(0, 0, 1),
    )
    materials = {
        "cladding": fdtdx.Material(permittivity=cladding_index**2),
        "core": fdtdx.Material(permittivity=core_index**2),
    }
    volume = fdtdx.SimulationVolume(partial_grid_shape=tuple(count), material=materials["cladding"])
    boundaries, constraints = fdtdx.boundary_objects_from_config(
        fdtdx.BoundaryConfig.from_uniform_bound(thickness=ABSORBER_CELLS, boundary_type="pml"),
        volume,
    )
    layer = _layer_class()(
        name="layer",
        partial_grid_shape=tuple(count),
        materials=materials,
        subpixel_smoothing=True,
        fill=fill,
    )
    # The source must stay clear of the smoothed cells at the faces of the guide.
    source_low = math.ceil((input_centre_um - input_width_um / 2) / cell - 1e-6)
    source_high = math.floor((input_centre_um + input_width_um / 2) / cell + 1e-6)
    source = fdtdx.UniformPlaneSource(
        name="source",
        partial_grid_shape=(1, source_high - source_low, layers),
        fixed_E_polarization_vector=(0, 1, 0),
        wave_character=middle,
        temporal_profile=fdtdx.GaussianPulseProfile(spectral_width=spread, center_wave=middle),
        direction="+",
    )
    detector = fdtdx.PhasorDetector(
        name="output",
        partial_grid_shape=(1, count[1] - 2 * ABSORBER_CELLS, count[2] - 2 * ABSORBER_CELLS),
        wave_characters=tuple(fdtdx.WaveCharacter(wavelength=w * um) for w in wavelengths_um),
        components=("Ey", "Ez", "Hy", "Hz"),
        scaling_mode="pulse",
        dft_subsample="auto",
    )
    constraints += [
        layer.place_at_center(volume),
        source.place_at_center(volume, axes=2),
        source.set_grid_coordinates(axes=1, sides="-", coordinates=count[1] // 2 + source_low),
        detector.place_at_center(volume, axes=(1, 2)),
        source.set_grid_coordinates(axes=0, sides="-", coordinates=count[0] // 2 - span),
        detector.set_grid_coordinates(axes=0, sides="-", coordinates=count[0] // 2 + span),
    ]
    key = jax.random.PRNGKey(0)
    objects, arrays, params, config, _ = fdtdx.place_objects(
        object_list=[volume, layer, source, detector, *boundaries.values()],
        config=config,
        constraints=constraints,
        key=key,
    )
    arrays, objects, _ = fdtdx.apply_params(arrays, objects, params, key)
    tick = time.perf_counter()
    _, arrays = fdtdx.run_fdtd(arrays=arrays, objects=objects, config=config, key=key)
    phasor = np.asarray(arrays.detector_states["output"]["phasor"])
    return {
        "field": phasor.reshape(len(wavelengths_um), 4, *phasor.shape[-2:]),
        "grid_um": cell,
        "elapsed_seconds": time.perf_counter() - tick,
    }


def _overlap(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return (a[:, 0] * b[:, 3].conj() - a[:, 1] * b[:, 2].conj()).sum(axis=(-2, -1))


def mode_power(field: np.ndarray) -> np.ndarray:
    return np.real(_overlap(field, field))


def mode_transmission(field: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Power in the reference's forward mode over the reference's power, per wavelength."""
    amplitude = _overlap(field, reference) + _overlap(reference, field).conj()
    return np.abs(amplitude / (2 * mode_power(reference))) ** 2
