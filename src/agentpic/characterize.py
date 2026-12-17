"""Characterize a PDK cross-section's mode model with FDTDX and record the evidence.

    uv run --group em python -m agentpic.characterize sin_demo_v1 strip [--write]

The method is validated before it is trusted: the same pipeline, group index included, runs on
a symmetric slab of the same materials and must reproduce the analytic slab dispersion
solution. The channel guide is then simulated at three grids per wavelength,
Richardson-extrapolated with the observed convergence order, and differenced across
wavelengths for the group index.
Material indices come from the PDK's Sellmeier data at each wavelength, so material
dispersion enters the group index. Results are simulations, not measurements: the source
is recorded as an uncalibrated characterization.
"""

from __future__ import annotations

import argparse
import json
import math
from importlib.metadata import version
from pathlib import Path

from scipy.optimize import brentq

from agentpic.backends.fdtd import frame, propagation_index
from agentpic.backends.planar_modes import solve
from agentpic.ir import PhysicsConfiguration

ROOT = Path(__file__).resolve().parents[2]
GRIDS_UM = (0.05, 0.04, 0.025)
WAVELENGTH_OFFSETS_UM = (-0.05, 0.0, 0.05)
DOMAIN_CHECK_LENGTHS_UM = (14.0, 20.0)
# The slab checks bound the method error after extrapolation. 1e-3 (0.06 %) is below the
# index shift of a 10 nm width change. The group index multiplies any wavelength trend in the
# index error by λ/Δλ = 15.5, so it is checked separately against the same bound.
# The plane source radiates, and what is left of that radiation beats with the channel mode in
# the detector. The beat moves with the domain length, so the coarsest grid is repeated with
# longer domains; the group index may move by at most half of the 0.5 % accuracy that a
# comparison with measured devices needs.
CRITERIA = {
    "slab_validation_error": 1e-3,
    "slab_group_index_error": 1e-3,
    "domain_length_effective_index": 1e-3,
    "domain_length_group_index": 5e-3,
    "phase_residual_rad": 0.05,
    "amplitude_spread": 0.1,
    "observed_order": (1.0, 3.0),
    "richardson_correction": 0.01,
}


def evidence_path(pdk: str, section: str) -> Path:
    return ROOT / "pdks" / f"{pdk}.{section}.characterization.json"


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


def sellmeier(material: dict, wavelength_um: float) -> float:
    """Index of an isotropic material; this FDTDX pipeline does not simulate anisotropic cores."""
    if material["model"] != "sellmeier":
        raise ValueError(
            f"{material['model']} material: the FDTDX characterization handles isotropic "
            "materials only; anisotropic cores need the ADR-011 mode characterization"
        )
    return sellmeier_index(material["terms"], wavelength_um)


def richardson(grids: tuple[float, ...], values: list[float]) -> dict:
    """Extrapolate three grid results to zero spacing with the observed order of convergence."""
    (h1, h2, h3), (n1, n2, n3) = grids, values
    ratio = (n1 - n2) / (n2 - n3)

    def mismatch(p: float) -> float:
        return (h1**p - h2**p) / (h2**p - h3**p) - ratio

    try:
        order = brentq(mismatch, 0.25, 6.0)
    except ValueError:
        order = float("nan")
    scale = (n2 - n3) / (h2**order - h3**order)
    limit = n3 - scale * h3**order
    return {"observed_order": order, "extrapolated": limit, "correction": n3 - limit}


def slab_reference(wavelength_um: float, core: float, cladding: float, thickness: float) -> float:
    configuration = PhysicsConfiguration(
        model_kind="layered_dielectric",
        wavelength_um=wavelength_um,
        polarization="TE",
        layers=[{"thickness_um": thickness, "refractive_index": core}],
        background_index=cladding,
        grid_step_um=0.01,
        padding_um=2.0,
        max_points=12000,
    )
    return solve(configuration, reference=True).effective_index


def slab_dispersion(core: dict, cladding: dict, thickness: float, wavelength_um: float) -> float:
    """Analytic slab effective index with both materials at their Sellmeier index."""
    n_core, n_clad = sellmeier(core, wavelength_um), sellmeier(cladding, wavelength_um)
    return slab_reference(wavelength_um, n_core, n_clad, thickness)


def group_index(indices: list[float], centre: float) -> float:
    """n_g = n − λ dn/dλ from indices at the three WAVELENGTH_OFFSETS_UM around `centre`."""
    low, mid, high = indices
    return mid - centre * (high - low) / (WAVELENGTH_OFFSETS_UM[2] - WAVELENGTH_OFFSETS_UM[0])


def slab_group_index(core: dict, cladding: dict, thickness: float, centre: float) -> dict:
    """Analytic slab group index, and the truncation error of the ±0.05 µm stencil on it."""
    step = 1e-4  # brentq resolves the index to 1e-14, so this difference is exact to ~1e-9

    def index(wl: float) -> float:
        return slab_dispersion(core, cladding, thickness, wl)

    exact = index(centre) - centre * (index(centre + step) - index(centre - step)) / (2 * step)
    stencil = group_index([index(centre + d) for d in WAVELENGTH_OFFSETS_UM], centre)
    return {"group_index": exact, "stencil_truncation_error": stencil - exact}


def converge(
    case: str,
    core: dict,
    cladding: dict,
    wavelength_um: float,
    width_um: float | None,
    thickness_um: float,
    sidewall_angle_deg: float = 90.0,
) -> dict:
    """Simulate one guide at every grid and extrapolate its effective index to zero spacing."""
    n_core, n_clad = sellmeier(core, wavelength_um), sellmeier(cladding, wavelength_um)
    found = [
        propagation_index(
            wavelength_um,
            n_core,
            n_clad,
            width_um,
            thickness_um,
            grid,
            sidewall_angle_deg=sidewall_angle_deg,
        )
        for grid in GRIDS_UM
    ]
    fit = richardson(GRIDS_UM, [run["effective_index"] for run in found])
    return {
        "point": {
            "wavelength_um": wavelength_um,
            "core_index": n_core,
            "cladding_index": n_clad,
            **fit,
        },
        "check": {
            "case": case,
            "wavelength_um": wavelength_um,
            "observed_order": fit["observed_order"],
            "richardson_correction": fit["correction"],
            "worst_phase_residual_rad": max(r["phase_residual_rad"] for r in found),
            "worst_amplitude_spread": max(r["amplitude_spread"] for r in found),
        },
        "runs": [{"case": case, **run} for run in found],
    }


def domain_length_check(
    width_um: float, thickness_um: float, sidewall_angle_deg: float, centre: float, channel: list
) -> dict:
    """Repeat the channel at the coarsest grid in longer domains; how far do n and n_g move?"""
    grid = GRIDS_UM[0]
    base = [next(r for r in c["runs"] if r["grid_um"] == grid) for c in channel]
    lengths = [base[0]["length_um"], *DOMAIN_CHECK_LENGTHS_UM]
    rows, runs = [], []
    for length in lengths:
        if length == lengths[0]:
            found = base
        else:
            found = [
                propagation_index(
                    r["wavelength_um"],
                    r["core_index"],
                    r["cladding_index"],
                    width_um,
                    thickness_um,
                    grid,
                    sidewall_angle_deg=sidewall_angle_deg,
                    length_um=length,
                )
                for r in base
            ]
            runs.extend({"case": "domain_length", **run} for run in found)
        indices = [run["effective_index"] for run in found]
        rows.append(
            {
                "length_um": length,
                "effective_indices": indices,
                "group_index": group_index(indices, centre),
            }
        )
    first = rows[0]
    return {
        "grid_um": grid,
        "lengths": rows,
        "effective_index_spread": max(
            abs(n - n0)
            for row in rows
            for n, n0 in zip(row["effective_indices"], first["effective_indices"], strict=True)
        ),
        "group_index_spread": max(abs(row["group_index"] - first["group_index"]) for row in rows),
        "runs": runs,
    }


def characterize(pdk: dict, section_name: str) -> dict:
    section = pdk["cross_sections"][section_name]
    mode = section["mode"]
    core, cladding = (pdk["materials"][section[k]] for k in ("core_material", "cladding_material"))
    width, thickness = section["width_um"], section["thickness_um"]
    sidewall = section.get("sidewall_angle_deg", 90.0)
    centre = mode["reference_wavelength_um"]
    wavelengths = [centre + d for d in WAVELENGTH_OFFSETS_UM]
    slab = [converge("slab_validation", core, cladding, wl, None, thickness) for wl in wavelengths]
    channel = [
        converge("channel", core, cladding, wl, width, thickness, sidewall) for wl in wavelengths
    ]
    checks = [c["check"] for c in slab + channel]
    domain = domain_length_check(width, thickness, sidewall, centre, channel)

    slab_points = [
        {**p, "analytic": a, "error": p["extrapolated"] - a}
        for p, a in (
            (c["point"], slab_dispersion(core, cladding, thickness, c["point"]["wavelength_um"]))
            for c in slab
        )
    ]
    analytic = slab_points[1]["analytic"]
    slab_index = slab_points[1]["extrapolated"]
    analytic_group = slab_group_index(core, cladding, thickness, centre)
    slab_group = group_index([p["extrapolated"] for p in slab_points], centre)
    channel_points = [c["point"] for c in channel]
    lo, hi = CRITERIA["observed_order"]
    passed = {
        "slab_validation": all(
            abs(p["error"]) <= CRITERIA["slab_validation_error"] for p in slab_points
        ),
        "slab_group_index": abs(slab_group - analytic_group["group_index"])
        <= CRITERIA["slab_group_index_error"],
        "domain_length_effective_index": domain["effective_index_spread"]
        <= CRITERIA["domain_length_effective_index"],
        "domain_length_group_index": domain["group_index_spread"]
        <= CRITERIA["domain_length_group_index"],
        "convergence_order": all(lo <= c["observed_order"] <= hi for c in checks),
        "richardson_correction": all(
            abs(c["richardson_correction"]) <= CRITERIA["richardson_correction"] for c in checks
        ),
        "phase_residual": all(
            c["worst_phase_residual_rad"] <= CRITERIA["phase_residual_rad"] for c in checks
        ),
        "amplitude_spread": all(
            c["worst_amplitude_spread"] <= CRITERIA["amplitude_spread"] for c in checks
        ),
    }
    return {
        "schema_version": "1.2",
        "pdk": pdk["name"],
        "cross_section": section_name,
        "method": (
            "FDTDX continuous-wave time-domain propagation; effective index from the phase of "
            "cross-section field projections; three grids per wavelength with Richardson "
            "extrapolation at the observed order; group index by central difference. The slab "
            "validation runs the same pipeline at every wavelength; the channel is repeated in "
            "longer domains at the coarsest grid to bound residual source radiation."
        ),
        "versions": {name: version(name) for name in ("fdtdx", "jax", "numpy", "scipy")},
        # What was simulated, so a later edit of the PDK geometry or materials is detected.
        "geometry": {"width_um": width, "thickness_um": thickness, "sidewall_angle_deg": sidewall},
        "materials": {
            role: {
                "name": section[f"{role}_material"],
                "terms": pdk["materials"][section[f"{role}_material"]]["terms"],
            }
            for role in ("core", "cladding")
        },
        "grids_um": list(GRIDS_UM),
        "criteria": CRITERIA,
        "validation": {
            "case": "symmetric slab, TE, same materials and thickness",
            "analytic_effective_index": analytic,
            "fdtd_extrapolated_effective_index": slab_index,
            "error": slab_index - analytic,
            "analytic_group_index": analytic_group["group_index"],
            "fdtd_group_index": slab_group,
            "group_index_error": slab_group - analytic_group["group_index"],
            "stencil_truncation_error": analytic_group["stencil_truncation_error"],
            "slab": slab_points,
        },
        "convergence": checks,
        "domain_length": {k: v for k, v in domain.items() if k != "runs"},
        "channel": channel_points,
        "mode": {
            "reference_wavelength_um": centre,
            "effective_index": round(channel_points[1]["extrapolated"], 5),
            "group_index": round(
                group_index([p["extrapolated"] for p in channel_points], centre), 4
            ),
        },
        "passed": passed,
        "accepted": all(passed.values()),
        "runs": [run for c in slab + channel for run in c["runs"]] + domain["runs"],
    }


SENSITIVITY_GRID_UM = 0.04
VARIED = ("width_um", "thickness_um", "sidewall_angle_deg", "cladding_index")


def sensitivity_path(pdk: str, section: str) -> Path:
    return ROOT / "pdks" / f"{pdk}.{section}.sensitivity.json"


def dispersion_at(
    core: dict,
    cladding: dict,
    centre: float,
    cells: dict,
    geometry: dict,
    cladding_offset: float = 0.0,
    label: dict | None = None,
) -> tuple[dict, list[dict]]:
    """Index and group index at the sensitivity grid, in a shared domain with a shared source.

    Every run records the variant it belongs to (`label`), its geometry and cladding offset.
    """
    runs = [
        {**(label or {}), "geometry": geometry, "cladding_offset": cladding_offset}
        | propagation_index(
            centre + d,
            sellmeier(core, centre + d),
            sellmeier(cladding, centre + d) + cladding_offset,
            geometry["width_um"],
            geometry["thickness_um"],
            SENSITIVITY_GRID_UM,
            sidewall_angle_deg=geometry["sidewall_angle_deg"],
            cells=cells,
        )
        for d in WAVELENGTH_OFFSETS_UM
    ]
    indices = [r["effective_index"] for r in runs]
    return {"effective_index": indices[1], "group_index": group_index(indices, centre)}, runs


def sensitivity(pdk: dict, section_name: str, evidence: dict) -> dict:
    """How the characterized mode moves with each declared process variation, and the budget.

    Each varied quantity is simulated one standard deviation either side of nominal at one
    grid; half the difference is its standard-uncertainty contribution. The alternative core
    material contributes half the difference it makes. Every variant shares one domain and one
    source, sized for the narrowest variant, so only the core (or, for the cladding variant,
    the cladding index) differs between them. The method's own contribution comes from the
    characterization evidence: the slab error, and the domain-length spread taken as a range
    (divided by √3). Evidence that simulated another geometry, other materials or another
    FDTDX than the PDK and this environment now have is refused.
    """
    section = pdk["cross_sections"][section_name]
    variation = section.get("variation") or {}
    materials = pdk["materials"]
    core = materials[section["core_material"]]
    cladding = materials[section["cladding_material"]]
    centre = section["mode"]["reference_wavelength_um"]
    nominal = {
        "width_um": section["width_um"],
        "thickness_um": section["thickness_um"],
        "sidewall_angle_deg": section.get("sidewall_angle_deg", 90.0),
    }
    alternative = variation.get("core_material_alternative")
    named = {"core": section["core_material"], "cladding": section["cladding_material"]}
    if alternative:
        named["alternative"] = alternative["material"]
    simulated = {role: {"name": n, "terms": materials[n]["terms"]} for role, n in named.items()}
    if (
        evidence["geometry"] != nominal
        or any(evidence["materials"][r] != simulated[r] for r in ("core", "cladding"))
        or evidence["versions"]["fdtdx"] != version("fdtdx")
    ):
        raise ValueError(
            f"{section_name}: the characterization evidence does not match the PDK geometry, "
            "materials or the installed FDTDX; characterize again first"
        )

    def varied(quantity: str, sign: int) -> dict:
        geometry = dict(nominal)
        if quantity in geometry:
            geometry[quantity] += sign * variation[quantity]["standard_deviation"]
        return geometry

    geometries = [nominal] + [
        varied(q, s) for q in VARIED if variation.get(q) and q in nominal for s in (-1, 1)
    ]
    shared = frame(
        min(g["width_um"] for g in geometries),
        min(g["thickness_um"] for g in geometries),
        max((g["sidewall_angle_deg"] for g in geometries), key=lambda a: abs(90 - a)),
        SENSITIVITY_GRID_UM,
    )
    base, runs = dispersion_at(
        core, cladding, centre, shared, nominal, label={"quantity": "nominal", "side": None}
    )
    items = []
    for quantity in VARIED:
        declared = variation.get(quantity)
        if not declared:
            continue
        sd = declared["standard_deviation"]
        sides = {}
        for name, sign in (("low", -1), ("high", 1)):
            offset = sign * sd if quantity == "cladding_index" else 0.0
            sides[name], found = dispersion_at(
                core,
                cladding,
                centre,
                shared,
                varied(quantity, sign),
                offset,
                label={"quantity": quantity, "side": name},
            )
            runs.extend(found)
        items.append(
            {
                "quantity": quantity,
                "standard_deviation": sd,
                "source_kind": declared["source"]["kind"],
                **sides,
                "effective_index_per_sd": (
                    sides["high"]["effective_index"] - sides["low"]["effective_index"]
                )
                / 2,
                "group_index_per_sd": (sides["high"]["group_index"] - sides["low"]["group_index"])
                / 2,
            }
        )
    if alternative:
        material = materials[alternative["material"]]
        low, high = material["validity_wavelength_um"]
        moved, found = dispersion_at(
            material,
            cladding,
            centre,
            shared,
            nominal,
            label={"quantity": "core_material", "side": alternative["material"]},
        )
        runs.extend(found)
        items.append(
            {
                "quantity": "core_material",
                "alternative": alternative["material"],
                "source_kind": alternative["source"]["kind"],
                "extrapolated": not (
                    low <= centre + WAVELENGTH_OFFSETS_UM[0]
                    and centre + WAVELENGTH_OFFSETS_UM[-1] <= high
                ),
                "value": moved,
                "effective_index_per_sd": (moved["effective_index"] - base["effective_index"]) / 2,
                "group_index_per_sd": (moved["group_index"] - base["group_index"]) / 2,
            }
        )
    method = {
        "group_index": {
            "slab_error": abs(evidence["validation"]["group_index_error"]),
            "domain_length": evidence["domain_length"]["group_index_spread"] / math.sqrt(3),
        },
        "effective_index": {
            "slab_error": max(abs(p["error"]) for p in evidence["validation"]["slab"]),
            "domain_length": evidence["domain_length"]["effective_index_spread"] / math.sqrt(3),
        },
    }

    def combined(key: str) -> float:
        terms = [i[f"{key}_per_sd"] for i in items] + list(method[key].values())
        return math.sqrt(sum(x**2 for x in terms))

    return {
        "schema_version": "1.0",
        "pdk": pdk["name"],
        "cross_section": section_name,
        "characterization": str(evidence_path(pdk["name"], section_name).relative_to(ROOT)),
        "versions": {name: version(name) for name in ("fdtdx", "jax", "numpy", "scipy")},
        "geometry": nominal,
        "materials": simulated,
        "grid_um": SENSITIVITY_GRID_UM,
        "cells": shared,
        "nominal_at_grid": base,
        "items": items,
        "method": method,
        "group_index": {
            "value": evidence["mode"]["group_index"],
            "standard_uncertainty": combined("group_index"),
        },
        "effective_index": {
            "value": evidence["mode"]["effective_index"],
            "standard_uncertainty": combined("effective_index"),
        },
        "runs": runs,
    }


def write_pdk(pdk_file: Path, section_name: str, evidence: dict) -> None:
    pdk = json.loads(pdk_file.read_text())
    mode = pdk["cross_sections"][section_name]["mode"]
    mode["effective_index"] = evidence["mode"]["effective_index"]
    mode["group_index"] = evidence["mode"]["group_index"]
    mode["source"] = {
        "kind": "characterization",
        "reference": (
            f"FDTDX {evidence['versions']['fdtdx']} time-domain characterization of this "
            "cross-section from the PDK Sellmeier materials; method validated on the analytic "
            "slab. A simulation, not a measurement."
        ),
        "calibrated": False,
        "evidence": str(evidence_path(pdk["name"], section_name).relative_to(ROOT)),
    }
    pdk_file.write_text(json.dumps(pdk, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdk")
    parser.add_argument("cross_section")
    exclusive = parser.add_mutually_exclusive_group()
    exclusive.add_argument("--write", action="store_true", help="update the PDK mode model")
    exclusive.add_argument(
        "--sensitivity",
        action="store_true",
        help="from the accepted evidence, simulate the declared process variation",
    )
    args = parser.parse_args()
    pdk_file = ROOT / "pdks" / f"{args.pdk}.json"
    if args.sensitivity:
        pdk = json.loads(pdk_file.read_text())
        evidence = json.loads(evidence_path(args.pdk, args.cross_section).read_text())
        if not evidence["accepted"]:
            raise SystemExit("Sensitivity needs an accepted characterization")
        result = sensitivity(pdk, args.cross_section, evidence)
        sensitivity_path(args.pdk, args.cross_section).write_text(
            json.dumps(result, indent=2) + "\n"
        )
        print(json.dumps({k: result[k] for k in ("group_index", "effective_index")}))
        return
    evidence = characterize(json.loads(pdk_file.read_text()), args.cross_section)
    target = evidence_path(args.pdk, args.cross_section)
    target.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps({k: evidence[k] for k in ("mode", "validation", "passed", "accepted")}))
    if not evidence["accepted"]:
        raise SystemExit("Characterization failed its acceptance criteria; PDK left unchanged")
    if args.write:
        write_pdk(pdk_file, args.cross_section, evidence)


if __name__ == "__main__":
    main()
