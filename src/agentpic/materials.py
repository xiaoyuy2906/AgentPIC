"""Optical indices from the PDK's Sellmeier data."""

import math


def sellmeier_index(terms: list[dict], wavelength_um: float) -> float:
    w2 = wavelength_um**2
    return math.sqrt(1 + sum(t["b"] * w2 / (w2 - t["c_um"] ** 2) for t in terms))


def principal_indices(material: dict, wavelength_um: float) -> tuple[float, float]:
    """Ordinary and extraordinary index; an isotropic material gives its one index twice."""
    if material["model"] == "uniaxial_sellmeier":
        return tuple(
            sellmeier_index(material[f"{axis}_terms"], wavelength_um)
            for axis in ("ordinary", "extraordinary")
        )
    index = sellmeier_index(material["terms"], wavelength_um)
    return index, index
