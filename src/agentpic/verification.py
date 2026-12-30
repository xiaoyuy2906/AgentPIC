"""Independent numerical and geometry checks; semantic verification lives in TypeScript.

This module deliberately does not import the SAX models or the layout builder, and it never
names a device family: the reference is dense network elimination of the submitted netlist.
Numerical agreement verifies the stated ideal models, not physical calibration.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from agentpic.circuit_reference import circuit_reference
from agentpic.ir import CheckResult, EngineeringIR
from agentpic.lvs import verify_lvs
from agentpic.pdk import (
    actuator_section,
    component,
    coupled_length,
    coupled_share,
    electrode_layers,
    optical_section,
)
from agentpic.pdk import layer as pdk_layer
from agentpic.spectral import sampling_adequacy, verify_measurements

LIMITATIONS = [
    "Demonstration SiN process; no foundry PDK or signoff rule deck.",
    "Ideal compact models are analytically checked, not calibrated to these polygons or measurements.",
    "No electromagnetic simulation, bend-loss model, manufacturing variation or thermal model.",
    "Connectivity is port-based with GDS geometry checks; this is not full foundry LVS.",
]


def _check(identifier: str, passed: bool, detail: str, **evidence) -> CheckResult:
    return CheckResult(
        id=identifier, status="pass" if passed else "fail", detail=detail, evidence=evidence
    )


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_KINDS = {"characterization", "measurement", "foundry"}
SPLITTING_GRID_DB = 0.05  # largest change of loss between the two finest grids
COUPLING_GRID = 0.01  # largest change of the coupled share between the two finest grids
COUPLING_FIT = 0.005  # largest difference between the fitted and the simulated share


def verify_models(ir: EngineeringIR) -> list[CheckResult]:
    """Which used compact models rest on electromagnetic evidence, and is that evidence intact?

    A path-extruded component inherits its cross-section's mode model; a fixed cell needs
    device-level evidence of its own. Characterization evidence must have passed its own
    acceptance criteria and must state exactly the values the PDK uses.
    """
    tech = ir.technology
    characterized, uncharacterized, records, problems = [], [], [], []
    extruded = []
    for kind in sorted({i.kind for i in ir.netlist.instances}):
        component = tech.components[kind]
        name = component.cell.cross_section
        if component.cell.factory == "push_pull_line":
            # Backed by both of its guides; verify_modulation checks the electrodes' evidence.
            for i in ir.netlist.instances:
                if i.kind == kind:
                    guide = tech.electrodes[i.voltage_control.electrodes].cross_section
                    extruded += [(name, kind), (guide, kind)]
            continue
        if component.cell.factory == "extrusion":
            extruded.append((name, kind))
        elif component.source.kind in EVIDENCE_KINDS:
            characterized.append(kind)
        else:
            uncharacterized.append(kind)
    for name, kind in dict.fromkeys(extruded):
        mode = tech.cross_sections[name].mode
        (characterized if mode.source.kind in EVIDENCE_KINDS else uncharacterized).append(kind)
        if mode.source.kind != "characterization":
            continue
        if any(r["cross_section"] == name for r in records):
            continue
        path = (ROOT / (mode.source.evidence or "")).resolve()
        try:
            if ROOT not in path.parents or not path.is_file():
                raise ValueError("evidence file missing")
            evidence = json.loads(path.read_text())
            stated = evidence["mode"]
            agree = (
                evidence["pdk"] == tech.name
                and evidence["cross_section"] == name
                and evidence["accepted"] is True
                and all(evidence["passed"].values())
                and stated["reference_wavelength_um"] == mode.reference_wavelength_um
                and abs(stated["effective_index"] - mode.effective_index) <= 5e-6
                and abs(stated["group_index"] - mode.group_index) <= 5e-5
            )
            if not agree:
                problems.append(f"{name}: evidence and PDK disagree or evidence was not accepted")
            records.append(
                {
                    "cross_section": name,
                    "evidence": mode.source.evidence,
                    "effective_index": stated["effective_index"],
                    "group_index": stated["group_index"],
                    "slab_validation_error": evidence["validation"]["error"],
                    "versions": evidence["versions"],
                }
            )
        except (OSError, ValueError, KeyError, TypeError) as exc:
            problems.append(f"{name}: {exc}")
            records.append({"cross_section": name, "evidence": mode.source.evidence})
    splittings, disagreements = verify_splitting(ir)
    characterized = sorted(set(characterized) - set(uncharacterized))
    uncharacterized = sorted(set(uncharacterized))
    checks = []
    if records:
        checks.append(
            _check(
                "mode_characterization",
                not problems,
                "Characterized mode models match evidence that passed its own acceptance criteria.",
                records=records,
                problems=problems,
            )
        )
    if splittings:
        checks.append(
            _check(
                "splitting_characterization",
                not disagreements,
                "Simulated power splitting is what its evidence states for the drawn cell, and two "
                "grids agree on it.",
                records=splittings,
                problems=disagreements,
            )
        )
    checks.append(
        CheckResult(
            id="electromagnetic_characterization",
            status="pass" if not uncharacterized else "not_run",
            detail=(
                "Every compact model used rests on electromagnetic or measured evidence."
                if not uncharacterized
                else "Some compact models used have no electromagnetic characterization: "
                + ", ".join(uncharacterized)
                + "."
            ),
            evidence={"characterized": characterized, "uncharacterized": uncharacterized},
        )
    )
    return checks


def verify_splitting(ir: EngineeringIR) -> tuple[list[dict], list[str]]:
    """Compare each used component's simulated splitting with the evidence behind it."""
    records, problems = [], []
    for kind in sorted({instance.kind for instance in ir.netlist.instances}):
        used = component(ir, kind)
        if used.coupling and used.source.kind == "characterization":
            record, found = verify_coupling(ir, kind)
            records.append(record)
            problems += found
            continue
        if used.splitting is None or used.source.kind != "characterization":
            continue
        records.append({"component": kind, "evidence": used.source.evidence})
        try:
            path = (ROOT / (used.source.evidence or "")).resolve()
            if ROOT not in path.parents or not path.is_file():
                raise ValueError("evidence file missing")
            evidence = json.loads(path.read_text())
            runs = [r for r in evidence["runs"] if r["settings"] == used.cell.settings]
            coarse, fine = sorted(runs, key=lambda r: r["layers"])[-2:]
            shift = max(abs(a - b) for a, b in zip(coarse["loss_db"], fine["loss_db"], strict=True))
            records[-1] |= {"loss_db": fine["loss_db"], "grid_shift_db": shift}
            if evidence["pdk"] != ir.technology.name:
                problems.append(f"{kind}: evidence belongs to another PDK")
            if (evidence["wavelength_um"], fine["bar"], fine["cross"]) != (
                used.splitting.wavelength_um,
                used.splitting.bar,
                used.splitting.cross,
            ):
                problems.append(f"{kind}: evidence and PDK disagree")
            if coarse["layers"] == fine["layers"] or shift > SPLITTING_GRID_DB:
                problems.append(f"{kind}: two grids do not agree on the loss")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            problems.append(f"{kind}: {exc}")
    return records, problems


def core_pieces(ir: EngineeringIR) -> int:
    """Separate pieces of core the circuit should give when every connection touches."""
    parent: dict[tuple[str, str], tuple[str, str]] = {}

    def root(node):
        parent.setdefault(node, node)
        while parent[node] != node:
            node = parent[node]
        return node

    for i in ir.netlist.instances:
        ports = [(i.name, p.name) for p in i.ports if p.domain == "optical"]
        # Side by side, each guide runs from its own input to its own output.
        apart = component(ir, i.kind).coupling or i.kind == "electro_optic_line"
        groups = [("o1", "o4"), ("o2", "o3")] if apart else [[name for _, name in ports]]
        for first, *others in groups:
            for other in others:
                parent[root((i.name, other))] = root((i.name, first))
    for edge in ir.netlist.connections:
        a, b = (edge.a.instance, edge.a.port), (edge.b.instance, edge.b.port)
        if a in parent and b in parent:
            parent[root(a)] = root(b)
    return len({root(node) for node in list(parent)})


def verify_coupling(ir: EngineeringIR, kind: str) -> tuple[dict, list[str]]:
    """The coupling law must reproduce every simulated length of the drawn cell."""
    used, problems = component(ir, kind), []
    record = {"component": kind, "evidence": used.source.evidence}
    try:
        path = (ROOT / (used.source.evidence or "")).resolve()
        if ROOT not in path.parents or not path.is_file():
            raise ValueError("evidence file missing")
        evidence = json.loads(path.read_text())
        law = used.coupling
        grids: dict[int, dict[float, np.ndarray]] = {}
        for run in evidence["runs"]:
            bar, cross = np.array(run["bar"]), np.array(run["cross"])
            grids.setdefault(run["layers"], {})[run["length_um"]] = cross / (bar + cross)
        coarse, fine = (grids[k] for k in sorted(grids)[-2:])
        shift = max(float(np.abs(fine[n] - coarse[n]).max()) for n in fine)
        wavelengths = np.array(evidence["wavelength_um"])
        error = max(
            float(np.abs(coupled_share(law, n, wavelengths) - share).max())
            for n, share in fine.items()
        )
        record |= {"fit_error": error, "grid_shift": shift, "lengths_um": sorted(fine)}
        if evidence["pdk"] != ir.technology.name:
            problems.append(f"{kind}: evidence belongs to another PDK")
        cell = {"factory": used.cell.factory, "settings": used.cell.settings}
        if evidence["cell"] != cell:
            problems.append(f"{kind}: evidence describes another cell")
        stated = [law.wavelength_um, law.per_um, law.bend_length_um]
        fit = evidence["fit"]
        if stated != [evidence["wavelength_um"], fit["per_um"], fit["bend_length_um"]]:
            problems.append(f"{kind}: evidence and PDK disagree")
        if error > COUPLING_FIT:
            problems.append(f"{kind}: the law misses a simulated share")
        if shift > COUPLING_GRID:
            problems.append(f"{kind}: two grids do not agree on the share")
        longest = coupled_length(law, used.validity.parameters["coupling_ratio"][1])
        if longest > max(fine):
            problems.append(f"{kind}: declared valid beyond the simulated lengths")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        problems.append(f"{kind}: {exc}")
    return record, problems


def verify_modulation(ir: EngineeringIR) -> list[CheckResult]:
    """Each used electrode's modulation model must be what its accepted evidence states, for the
    geometry and materials the PDK now has."""
    tech = ir.technology
    used = sorted({i.voltage_control.electrodes for i in ir.netlist.instances if i.voltage_control})
    if not used:
        return []
    records, problems = [], []
    pdk = tech.model_dump(mode="json")
    for name in used:
        line = pdk["electrodes"][name]
        model = line.pop("modulation")
        source = model.pop("source")
        records.append({"electrodes": name, "evidence": source["evidence"], **model})
        if source["kind"] != "characterization":
            problems.append(f"{name}: modulation model is not characterized")
            continue
        path = (ROOT / (source["evidence"] or "")).resolve()
        try:
            if ROOT not in path.parents or not path.is_file():
                raise ValueError("evidence file missing")
            evidence = json.loads(path.read_text())
            # The evidence records PDK data as written; the contract adds defaults to it.
            inputs = evidence["inputs"]
            section = tech.cross_sections[line["cross_section"]]
            stated = [
                (type(tech.electrodes[name]), {**inputs["line"]}, line, {"modulation"}),
                (
                    type(section),
                    inputs["cross_section"],
                    pdk["cross_sections"][line["cross_section"]],
                    {"mode"},
                ),
                *(
                    (type(tech.materials[n]), m, pdk["materials"][n], set())
                    for n, m in inputs["materials"].items()
                ),
            ]
            same = all(
                kind.model_validate_json(json.dumps(found)).model_dump(mode="json", exclude=skip)
                == {k: v for k, v in now.items() if k not in skip}
                for kind, found, now, skip in stated
            )
            if not (
                evidence["pdk"] == tech.name
                and evidence["electrodes"] == name
                and evidence["accepted"] is True
                and all(evidence["passed"].values())
                and evidence["modulation"] == model
                and same
            ):
                problems.append(f"{name}: evidence and PDK disagree or evidence was not accepted")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            problems.append(f"{name}: {exc}")
    return [
        _check(
            "modulation_characterization",
            not problems,
            "Modulation models match accepted simulation evidence for the PDK's geometry and "
            "materials; they are not calibrated against a fabricated device.",
            records=records,
            problems=problems,
        )
    ]


def verify_simulation(ir: EngineeringIR, simulation: dict) -> list[CheckResult]:
    wavelengths = np.asarray(simulation["wavelength_nm"], dtype=float)
    spec = ir.specification
    size = len(spec.port_order)
    try:
        real, imag = np.asarray(simulation["s_real"]), np.asarray(simulation["s_imag"])
        if real.shape != imag.shape:
            raise ValueError("Real and imaginary shapes differ")
        matrix = real + 1j * imag
    except ValueError:
        return [_check("simulation_shape_and_finiteness", False, "Malformed complex matrix.")]
    controlled = any(i.phase_control is not None for i in ir.netlist.instances)
    calibration = (
        verify_models(ir)
        + verify_modulation(ir)
        + verify_heating(ir)
        + (
            [
                CheckResult(
                    id="phase_actuation_calibration",
                    status="not_run",
                    detail="Optical phase is specified directly. No measurement relates it to voltage, current, power or temperature; a stated heater power is a simulation.",
                    evidence={},
                )
            ]
            if controlled
            else []
        )
    )
    expected_grid = np.linspace(
        spec.wavelength_nm - spec.sweep_span_nm / 2,
        spec.wavelength_nm + spec.sweep_span_nm / 2,
        spec.sweep_points,
    )
    if (
        matrix.shape != (spec.sweep_points, size, size)
        or wavelengths.shape != expected_grid.shape
        or not np.all(np.isfinite(matrix))
        or not np.all(np.isfinite(wavelengths))
        or simulation["ports"] != list(spec.port_order)
    ):
        return calibration + [
            _check(
                "simulation_shape_and_finiteness",
                False,
                "Invalid scattering data shape, values or ports.",
            )
        ]
    try:
        expected = circuit_reference(ir, wavelengths)
        sampling = sampling_adequacy(ir, wavelengths, matrix)
    except (ValueError, np.linalg.LinAlgError) as exc:
        return calibration + [
            _check(
                "independent_circuit_agreement",
                False,
                "Independent reference could not resolve the network.",
                error=str(exc),
            )
        ]
    if not np.all(np.isfinite(expected)):
        return calibration + [
            _check("independent_circuit_agreement", False, "Independent reference is not finite.")
        ]
    error = float(np.max(np.abs(matrix - expected)))
    reciprocity = float(np.max(np.abs(matrix - matrix.transpose(0, 2, 1))))
    unitary_error = float(np.max(np.abs(matrix.conj().transpose(0, 2, 1) @ matrix - np.eye(size))))
    largest_gain = float(np.max(np.linalg.svd(matrix, compute_uv=False)))
    return (
        calibration
        + [
            _check(
                "simulation_shape_and_finiteness",
                True,
                "Complex matrix dimensions, finiteness and explicit optical port order agree.",
                ports=list(spec.port_order),
                shape=list(matrix.shape),
            ),
            _check(
                "simulation_grid",
                np.allclose(wavelengths, expected_grid, rtol=0, atol=1e-9),
                "Spectrum covers the requested wavelength range and center.",
            ),
            _check(
                "independent_circuit_agreement",
                error < 1e-9,
                "Full complex SAX S-matrix agrees with independent NumPy network elimination.",
                max_complex_error=error,
                tolerance=1e-9,
            ),
            _check(
                "reciprocity", reciprocity < 1e-10, "S equals its transpose.", max_error=reciprocity
            ),
            _check(
                "passivity",
                largest_gain <= 1 + 1e-10,
                "Largest singular value does not exceed unity.",
                max_singular_value=largest_gain,
            ),
            _check(
                "lossless_power_balance",
                unitary_error < 1e-10,
                "All optical inputs satisfy S†S=I for the stated lossless model.",
                max_error=unitary_error,
            )
            if lossless(ir)
            else CheckResult(
                id="lossless_power_balance",
                status="not_run",
                detail="Guides or couplers have loss, so power is not conserved; passivity "
                "and the independent network still bound it.",
                evidence={"max_error": unitary_error},
            ),
            sampling,
        ]
        + verify_measurements(ir, wavelengths, matrix)
    )


def verify_heating(ir: EngineeringIR) -> list[CheckResult]:
    """Each used heater model must be what its accepted evidence states for the PDK's own data."""
    from agentpic.thermal import model_inputs

    tech = ir.technology.model_dump(mode="json")
    problems, records = [], []
    for kind in sorted({i.kind for i in ir.netlist.instances}):
        heating = tech["components"][kind].get("heating")
        if heating is None or heating["source"]["kind"] != "characterization":
            continue
        records.append({"component": kind, "evidence": heating["source"]["evidence"]})
        path = (ROOT / (heating["source"]["evidence"] or "")).resolve()
        try:
            if not path.is_relative_to(ROOT) or not path.is_file():
                raise ValueError("evidence file missing")
            evidence = json.loads(path.read_text())
            if (
                evidence["pdk"] != tech["name"]
                or evidence["component"] != kind
                or evidence["accepted"] is not True
                or evidence["largest_relative_change"] > evidence["criterion"]
                or evidence["inputs"] != model_inputs(tech, kind)
                or any(heating[k] != v for k, v in evidence["model"].items())
            ):
                problems.append(f"{kind}: evidence and PDK disagree or evidence was not accepted")
        except (OSError, KeyError, ValueError) as exc:
            problems.append(f"{kind}: {exc}")
    if not records:
        return []
    return [
        _check(
            "heater_characterization",
            not problems,
            "Heater power and temperature match accepted simulation evidence for this stack.",
            records=records,
            problems=problems,
        )
    ]


def verify_voltage_curves(ir: EngineeringIR, curves: list[dict]) -> list[CheckResult]:
    """Solve the network again, without SAX, at every voltage of every curve."""
    error = 0.0
    for curve in curves:
        changed = ir.model_copy(deep=True)
        line = next(i for i in changed.netlist.instances if i.name == curve["instance"])
        ports = list(ir.specification.port_order)
        rows = [ports.index(p) for p in curve["output_ports"]]
        column = ports.index(curve["input_port"])
        for voltage, power in zip(curve["voltage_v"], curve["power"], strict=True):
            line.voltage_control.voltage_v = voltage
            matrix = circuit_reference(changed, np.array([curve["wavelength_nm"]]))[0]
            error = max(error, float(np.max(np.abs(np.abs(matrix[rows, column]) ** 2 - power))))
    return [
        _check(
            "independent_voltage_curve_agreement",
            error < 1e-9,
            "Output against voltage agrees with independent NumPy network elimination.",
            max_power_error=error,
        )
    ]


def lossless(ir: EngineeringIR) -> bool:
    tech = ir.technology
    if any(component(ir, i.kind).splitting for i in ir.netlist.instances):
        return False
    used = (
        {
            optical_section(ir, i.kind).mode.loss_db_per_cm
            for i in ir.netlist.instances
            if i.length_um
        }
        | {
            tech.cross_sections[
                tech.electrodes[i.voltage_control.electrodes].cross_section
            ].mode.loss_db_per_cm
            for i in ir.netlist.instances
            if i.voltage_control
        }
        | {
            tech.electrodes[i.voltage_control.electrodes].modulation.metal_loss_db_per_cm
            for i in ir.netlist.instances
            if i.voltage_control
        }
    )
    return used <= {0}


def verify_geometry(ir: EngineeringIR, metadata: dict, gds_path: Path) -> list[CheckResult]:
    import klayout.db as kdb

    layout = kdb.Layout()
    layout.read(str(gds_path))
    tops = list(layout.top_cells())
    if len(tops) != 1:
        return [_check("gds_readback", False, "Exported GDS must have exactly one top cell.")]
    top, rules, waveguide = tops[0], ir.technology.rules, optical_section(ir)
    layer = layout.find_layer(*pdk_layer(ir, waveguide))
    if layer is None:
        return [_check("gds_readback", False, "Core layer is missing in exported GDS.")]
    region = kdb.Region(top.begin_shapes_rec(layer)).merged()
    width = int(np.ceil(rules.minimum_width_um / layout.dbu))
    space = int(np.ceil(rules.minimum_spacing_um / layout.dbu))
    # Corners of 80° and more are not narrow places: a guide cut off at its end may meet its own
    # side at slightly less than a right angle.
    width_errors = region.width_check(width, False, kdb.Metrics.Euclidian, 80).count()
    spacing_errors = region.space_check(space).count()
    connected_regions, expected_regions = region.count(), core_pieces(ir)
    corridor_missing_area = 0.0
    minimum_radius = float("inf")
    for points in metadata["centerlines_um"].values():
        points = np.asarray(points)
        integer_points = [
            kdb.Point(round(x / layout.dbu), round(y / layout.dbu)) for x, y in points
        ]
        corridor = kdb.Region(
            kdb.Path(integer_points, round(0.4 * waveguide.width_um / layout.dbu)).polygon()
        )
        corridor_missing_area += float((corridor - region).area() * layout.dbu**2)
        a, b = points[1:-1] - points[:-2], points[2:] - points[1:-1]
        cross = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
        numerator = (
            np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1) * np.linalg.norm(a + b, axis=1)
        )
        curved = (cross > 1e-9) & (numerator > 1e-9)
        if np.any(curved):
            minimum_radius = min(
                minimum_radius, float(np.min(numerator[curved] / (2 * cross[curved])))
            )
    return (
        verify_lvs(ir, metadata, layout, top, region)
        + verify_actuators(ir, metadata, layout, top, region)
        + verify_etched_film(ir, layout, top, region)
        + verify_lines(ir, metadata, layout, top, region)
        + [
            _check(
                "gds_readback",
                not region.is_empty() and top.name == metadata["top_cell"],
                "Independent KLayout reader opens the exported GDS and finds its core geometry.",
                area_um2=float(region.area() * layout.dbu**2),
                dbu_um=layout.dbu,
            ),
            _check(
                "gds_connected_core",
                connected_regions == expected_regions,
                "The core geometry has as many separate pieces as the circuit says: guides that "
                "only run side by side in a coupler do not touch.",
                regions=connected_regions,
                expected_regions=expected_regions,
            ),
            _check(
                "demo_minimum_width",
                width_errors == 0,
                "KLayout width check against the explicit demonstration rule.",
                threshold_um=rules.minimum_width_um,
                violations=width_errors,
            ),
            _check(
                "demo_minimum_spacing",
                spacing_errors == 0,
                "KLayout spacing check against the explicit demonstration rule.",
                threshold_um=rules.minimum_spacing_um,
                violations=spacing_errors,
            ),
            _check(
                "gds_contains_waveguide_centerlines",
                corridor_missing_area < 1e-6,
                "Every waveguide centerline corridor is contained in the exported GDS core.",
                missing_area_um2=corridor_missing_area,
            ),
            _check(
                "demo_bend_radius",
                minimum_radius >= rules.bend_radius_um - 0.01,
                "Centerline circumradii meet the demonstration bend-radius rule; straight-only layouts have no bends.",
                minimum_radius_um=minimum_radius if np.isfinite(minimum_radius) else None,
            ),
        ]
    )


def verify_etched_film(ir, layout, top, core):
    """A rib needs its unetched film drawn under and beside every ridge."""
    import klayout.db as kdb

    section = optical_section(ir)
    if section.slab_layer is None:
        return []
    index = layout.find_layer(*ir.technology.layers[section.slab_layer])
    film = kdb.Region(top.begin_shapes_rec(index)).merged() if index is not None else kdb.Region()
    # Ridge ends at the external ports have nothing beyond them, so look beside the ridge only.
    margin = round(1.0 / layout.dbu)
    missing = core.sized(margin) - film
    ends = kdb.Region()
    for x in (core.bbox().left, core.bbox().right):
        ends += kdb.Region(
            kdb.Box(x - margin, core.bbox().bottom - margin, x + margin, core.bbox().top + margin)
        )
    exposed = float((missing - ends).area() * layout.dbu**2)
    return [
        _check(
            "etched_film_coverage",
            not film.is_empty() and exposed == 0,
            "The unetched film extends at least 1 µm beyond every ridge edge.",
            uncovered_area_um2=exposed,
        )
    ]


def verify_lines(ir, metadata, layout, top, core):
    """Electro-optic lines, rebuilt from their port positions, PDK electrodes and cell settings."""
    import klayout.db as kdb

    lines = [i for i in ir.netlist.instances if i.kind == "electro_optic_line"]
    if not lines:
        return []
    dbu, rules = layout.dbu, ir.technology.rules
    metal = kdb.Region()
    for found in electrode_layers(ir):
        index = layout.find_layer(*found)
        if index is not None:
            metal += kdb.Region(top.begin_shapes_rec(index))
    metal.merge()
    s = ir.technology.components["electro_optic_line"].cell.settings
    access = s["fan_out_um"] + s["pad_straight_um"] + s["pad_taper_um"]
    uniform_error, terminals, radii, uncovered = 0.0, True, [], 0.0
    for instance in lines:
        e = ir.technology.electrodes[instance.voltage_control.electrodes]
        guide = ir.technology.cross_sections[e.cross_section]
        ports = metadata["ports"][instance.name]
        at = {name: np.asarray(p["center_um"], float) for name, p in ports.items()}
        origin = (at["o1"] + at["o2"]) / 2
        across = (at["o2"] - at["o1"]) / np.linalg.norm(at["o2"] - at["o1"])
        along = np.array([across[1], -across[0]])
        length = instance.length_um + 2 * access
        for name, x, y in (
            ("o1", 0, -s["port_pitch_um"] / 2),
            ("o2", 0, s["port_pitch_um"] / 2),
            ("o3", length, s["port_pitch_um"] / 2),
            ("o4", length, -s["port_pitch_um"] / 2),
            ("e1", s["fan_out_um"], 0),
            ("e2", length - s["fan_out_um"], 0),
        ):
            terminals &= bool(np.linalg.norm(origin + along * x + across * y - at[name]) <= 0.001)

        def box(x0, x1, y0, y1, origin=origin, along=along, across=across):
            a, b = (origin + along * x + across * y for x, y in ((x0, y0), (x1, y1)))
            return kdb.Region(kdb.Box(*(round(v / dbu) for v in (*a, *b))))

        x0, x1 = access, access + instance.length_um
        half, gap = e.signal_width_um / 2, e.gap_um
        edge = half + gap + e.ground_width_um
        window = box(x0, x1, -edge - 5, edge + 5)
        conductors = (
            box(x0, x1, -half, half)
            + box(x0, x1, half + gap, edge)
            + box(x0, x1, -edge, -half - gap)
        )
        middle, w = half + gap / 2, guide.width_um / 2
        guides = box(x0, x1, middle - w, middle + w) + box(x0, x1, -middle - w, -middle + w)
        uniform_error += ((metal & window) ^ conductors).area() * dbu**2
        uniform_error += ((core & window) ^ guides).area() * dbu**2
        # What a ground-signal-ground probe lands on, at both ends.
        scale = s["pad_signal_um"] / e.signal_width_um
        inner, start, run = (half + gap) * scale, s["fan_out_um"], s["pad_straight_um"]
        for a in (start, length - start - run):
            pads = box(a, a + run, -half * scale, half * scale)
            pads += box(a, a + run, inner, inner + s["pad_ground_um"])
            pads += box(a, a + run, -inner - s["pad_ground_um"], -inner)
            uncovered += (pads - metal).area() * dbu**2
        # Tightest curvature of a raised-cosine step of height h over length l is π²h/2l².
        pad = middle * s["pad_signal_um"] / e.signal_width_um
        for height, run in (
            (pad - s["port_pitch_um"] / 2, s["fan_out_um"]),
            (pad - middle, s["pad_taper_um"]),
        ):
            radii.append(float(2 * run**2 / (np.pi**2 * abs(height))))
    covered = float((core & metal).area() * dbu**2)
    vertices = max(
        shape.polygon.num_points()
        for index in layout.layer_indexes()
        for cell in layout.each_cell()
        for shape in cell.shapes(index).each(kdb.Shapes.SPolygons)
    )
    violations = (
        metal.width_check(round(rules.minimum_width_um / dbu)).count()
        + metal.space_check(round(rules.minimum_spacing_um / dbu)).count()
    )
    return [
        _check(
            "electrode_line_geometry",
            uniform_error < 1e-6 and metal.count() == 3 * len(lines),
            "Along the modulated length, GDS metal and guides equal the characterized electrodes "
            "with a guide in the middle of each gap; signal and grounds are separate conductors.",
            symmetric_difference_area_um2=float(uniform_error),
            conductors=metal.count(),
        ),
        _check(
            "electrode_line_terminals",
            terminals,
            "Optical ports and signal pads sit where the cell settings and line length put them.",
        ),
        _check(
            "electrode_probe_pads",
            uncovered < 0.1,
            "Signal and ground pads have their full declared width where a probe lands.",
            missing_metal_um2=float(uncovered),
        ),
        _check(
            "guides_clear_of_electrodes",
            covered == 0,
            "No guide passes under or over electrode metal, pads and tapers included.",
            overlap_area_um2=covered,
        ),
        _check(
            "electrode_line_bends",
            min(radii) >= rules.bend_radius_um,
            "Fan-out and taper curves stay above the PDK bend radius.",
            minimum_radius_um=min(radii),
        ),
        _check(
            "gds_polygon_size",
            vertices <= 4095,
            "Every stored polygon fits in a classic GDS record.",
            maximum_vertices=vertices,
        ),
        _check(
            "electrode_metal_rules",
            violations == 0,
            "Electrode metal satisfies the PDK's width and spacing rules.",
            violations=violations,
        ),
    ]


def verify_actuators(ir, metadata, layout, top, core):
    """Read actual metal polygons independently; infer placement from optical centerlines."""
    import klayout.db as kdb

    controls = {i.name: i.phase_control for i in ir.netlist.instances if i.kind == "phase_shifter"}
    actual = metadata.get("actuators", {})
    if not controls and not actual:
        return []
    if set(controls) != set(actual):
        return [
            _check(
                "phase_layout_intent",
                False,
                "Actuator instances do not match controlled primitives.",
            )
        ]
    rules, heater = ir.technology.rules, actuator_section(ir)
    optical_width = optical_section(ir, "phase_shifter").width_um
    layer = layout.find_layer(*pdk_layer(ir, heater))
    metal = kdb.Region(top.begin_shapes_rec(layer)).merged() if layer is not None else kdb.Region()
    expected = kdb.Region()
    intent_ok, terminal_ok = True, True
    max_length_error = 0.0
    for name, control in controls.items():
        actuator = actual[name]
        points = np.asarray(actuator["centerline_um"], dtype=float)
        route = np.asarray(metadata["centerlines_um"][name], dtype=float)
        # Independently locate the longest straight section of the optical centerline.
        steps = np.linalg.norm(np.diff(route, axis=0), axis=1)
        k = int(np.argmax(steps))
        a, b = route[k], route[k + 1]
        unit = (b - a) / steps[k]
        heading = float(np.degrees(np.arctan2(unit[1], unit[0])))
        expected_ends = np.array(
            [
                (a + b) / 2 - unit * control.active_length_um / 2,
                (a + b) / 2 + unit * control.active_length_um / 2,
            ]
        )
        intent_ok &= (
            tuple(actuator["layer"]) == pdk_layer(ir, heater)
            and abs(actuator["width_um"] - heater.width_um) <= 0.001
            and float(np.max(np.linalg.norm(points - expected_ends, axis=1))) <= 0.001
            and steps[k] >= control.active_length_um
        )
        length_error = abs(np.linalg.norm(points[1] - points[0]) - control.active_length_um)
        max_length_error = max(max_length_error, float(length_error))
        for j, port_name in enumerate(("e1", "e2")):
            port = metadata["ports"][name].get(port_name)
            facing = heading + (180 if j == 0 else 0)
            terminal_ok &= bool(port) and (
                port["domain"] == "electrical"
                and np.linalg.norm(np.asarray(port["center_um"]) - points[j]) <= 0.001
                and abs(port["width_um"] - heater.width_um) <= 0.001
                and abs((port["orientation_deg"] - facing + 180) % 360 - 180) <= 1e-6
            )
        integer_points = [
            kdb.Point(round(x / layout.dbu), round(y / layout.dbu)) for x, y in points
        ]
        expected += kdb.Region(
            kdb.Path(integer_points, round(heater.width_um / layout.dbu)).polygon()
        )
        optical_corridor = kdb.Region(
            kdb.Path(integer_points, round(0.4 * optical_width / layout.dbu)).polygon()
        )
        intent_ok &= (optical_corridor - core).area() == 0
    discrepancy = float((metal ^ expected.merged()).area() * layout.dbu**2)
    rule = round(rules.minimum_width_um / layout.dbu)
    violations = (
        metal.width_check(rule).count()
        + metal.space_check(round(rules.minimum_spacing_um / layout.dbu)).count()
    )
    return [
        _check(
            "phase_layout_intent",
            bool(intent_ok) and max_length_error <= 0.001,
            "Active metal lies on the intended straight optical segment with declared dimensions.",
            maximum_length_error_um=max_length_error,
        ),
        _check(
            "gds_actuator_geometry",
            discrepancy < 1e-6 and metal.count() == len(controls),
            "Actual GDS metal matches every intended actuator footprint.",
            symmetric_difference_area_um2=discrepancy,
            metal_regions=metal.count(),
        ),
        _check(
            "actuator_terminal_alignment",
            bool(terminal_ok),
            "Exposed electrical terminals match the two physical metal ends.",
        ),
        _check(
            "demo_metal_rules",
            violations == 0,
            "Metal satisfies explicit demonstration width/spacing rules.",
            violations=violations,
        ),
    ]


def verify_tuning(ir: EngineeringIR, tuning: dict) -> list[CheckResult]:
    """Replay every recorded candidate with independent network elimination, without SAX."""
    request = ir.specification.tuning
    if request is None:
        return [_check("tuning_trace_reference", False, "No tuning request")]
    wavelengths = np.array([t.wavelength_nm for t in request.targets])
    ports = list(ir.specification.port_order)
    error = 0.0
    for entry in tuning["evaluation_trace"]:
        candidate = ir.model_copy(deep=True)
        for instance in candidate.netlist.instances:
            if instance.name in entry["controls"] and instance.phase_control is not None:
                instance.phase_control.phase_rad = entry["controls"][instance.name]
        scattering = circuit_reference(candidate, wavelengths)
        powers = np.array(
            [
                abs(scattering[i, ports.index(t.output_port), ports.index(t.input_port)]) ** 2
                for i, t in enumerate(request.targets)
            ]
        )
        recorded = np.asarray(entry["powers"])
        if recorded.shape != powers.shape or not np.all(np.isfinite(recorded)):
            return [_check("tuning_trace_reference", False, "Invalid candidate powers")]
        error = max(error, float(np.max(np.abs(powers - recorded))))
    return [
        _check(
            "tuning_trace_reference",
            error < 1e-9,
            "Every candidate agrees with independent network elimination; this is not physical calibration.",
            maximum_power_error=error,
            candidates=len(tuning["evaluation_trace"]),
        )
    ]
