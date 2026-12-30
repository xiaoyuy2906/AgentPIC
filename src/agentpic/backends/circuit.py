"""SAX circuit adapter with explicit ideal compact-model assumptions."""

from functools import partial

import numpy as np

from agentpic.ir import EngineeringIR
from agentpic.pdk import component, coupled_length, optical_section
from agentpic.push_pull import PushPullLine

# Compact models this backend implements, keyed by PDK model name, with their versions.
IMPLEMENTED = {
    "ideal_coupler": "ideal_coupler_v1",
    "sampled_coupler": "sampled_coupler_v1",
    "length_set_coupler": "length_set_coupler_v1",
    "waveguide": "ideal_sin_waveguide_v1",
    "phase_shifter": "ideal_phase_shifter_v1",
    "electro_optic_line": "push_pull_line_v1",
}


def model_versions(ir: EngineeringIR) -> str:
    """Check every used PDK model is implemented here and name the combination."""
    used = {}
    for kind in sorted({i.kind for i in ir.netlist.instances}):
        model = component(ir, kind).model
        if IMPLEMENTED.get(model.name) != model.version:
            raise ValueError(f"SAX backend does not implement {model.name} {model.version}")
        used[model.name] = model.version
    return "+".join(used.values())


class SAXBackend:
    name = "sax"

    def simulate(self, ir: EngineeringIR) -> dict:
        return simulate(ir)


def build_circuit(ir: EngineeringIR):
    """Build once; callers may override per-instance phase settings for each evaluation."""
    if any(i.length_um is None for i in ir.netlist.instances if i.kind != "ideal_coupler"):
        raise ValueError("waveguide lengths must be resolved before circuit simulation")
    import jax

    jax.config.update("jax_enable_x64", True)
    import jax.numpy as jnp
    import sax

    def ideal_coupler(wl=1.55, coupling=0.5):
        through = jnp.sqrt(1 - coupling) * jnp.ones_like(jnp.asarray(wl))
        cross = 1j * jnp.sqrt(coupling) * jnp.ones_like(jnp.asarray(wl))
        return sax.reciprocal(
            {("o1", "o4"): through, ("o2", "o3"): through, ("o1", "o3"): cross, ("o2", "o4"): cross}
        )

    def sampled_coupler(wl=1.55, at=None, bar=None, cross=None):
        # Simulated powers; the outputs are taken in quadrature, as in the ideal coupler.
        through = jnp.sqrt(jnp.interp(jnp.asarray(wl), at, bar))
        over = 1j * jnp.sqrt(jnp.interp(jnp.asarray(wl), at, cross))
        return sax.reciprocal(
            {("o1", "o4"): through, ("o2", "o3"): through, ("o1", "o3"): over, ("o2", "o4"): over}
        )

    def waveguide(wl=1.55, length_um=1.0, neff=1.8, ng=1.9, wl0=1.55, loss=0.0):
        wl = jnp.asarray(wl)
        index = neff + (neff - ng) * (wl - wl0) / wl0
        amplitude = 10 ** (-loss * length_um / 1e4 / 20)
        propagation = amplitude * jnp.exp(2j * jnp.pi * index * length_um / wl)
        return sax.reciprocal({("o1", "o2"): propagation})

    def length_set_coupler(
        wl=1.55, length_um=0.0, path_um=0.0, at=None, per_um=None, bends=None, guide=None
    ):
        where = jnp.asarray(wl)
        angle = jnp.interp(where, at, per_um) * (length_um + jnp.interp(where, at, bends))
        delay = waveguide(wl, path_um, **guide)[("o1", "o2")]
        through, over = jnp.cos(angle) * delay, 1j * jnp.sin(angle) * delay
        return sax.reciprocal(
            {("o1", "o4"): through, ("o2", "o3"): through, ("o1", "o3"): over, ("o2", "o4"): over}
        )

    def phase_shifter(wl=1.55, length_um=1.0, neff=1.8, ng=1.9, wl0=1.55, loss=0.0, phase_rad=0.0):
        passive = waveguide(wl, length_um, neff, ng, wl0, loss)
        # Commanded optical path change; no electrical-to-phase calibration is implied.
        tuning = jnp.exp(1j * phase_rad * wl0 / jnp.asarray(wl))
        return {ports: value * tuning for ports, value in passive.items()}

    def electro_optic_line(
        wl=1.55,
        length_um=1.0,
        access_um=0.0,
        voltage_v=0.0,
        vpi_length_v_um=1.0,
        access=None,
        active=None,
        metal_loss=0.0,
        wl0=1.55,
    ):
        ends = waveguide(wl, 2 * access_um, **access)[("o1", "o2")]
        passive = ends * waveguide(wl, length_um, **active)[("o1", "o2")]
        passive = passive * 10 ** (-metal_loss * length_um / 1e4 / 20)
        # Opposite fields in the two gaps: the upper guide advances as the lower one retards.
        phase = jnp.pi * voltage_v * length_um / vpi_length_v_um * wl0 / jnp.asarray(wl)
        return sax.reciprocal(
            {
                ("o2", "o3"): passive * jnp.exp(1j * phase),
                ("o1", "o4"): passive * jnp.exp(-1j * phase),
            }
        )

    def guide_settings(mode) -> dict:
        return {
            "neff": mode.effective_index,
            "ng": mode.group_index,
            "wl0": mode.reference_wavelength_um,
            "loss": mode.loss_db_per_cm,
        }

    model_versions(ir)
    instances = {}
    # SAX settings are numeric; lines and sampled couplers get models bound to their own data.
    bound = {}
    couplers = any(i.kind == "ideal_coupler" for i in ir.netlist.instances)
    for instance in ir.netlist.instances:
        if instance.kind == "ideal_coupler":
            if component(ir, instance.kind).splitting:
                instances[instance.name] = {"component": "sampled_coupler", "settings": {}}
                continue
            coupling = component(ir, instance.kind).coupling
            if coupling:
                length = coupled_length(coupling, instance.coupling_ratio)
                bound[f"coupler_{instance.name}"] = partial(
                    length_set_coupler,
                    length_um=length,
                    path_um=coupling.access_path_um + length,
                    at=jnp.asarray(coupling.wavelength_um),
                    per_um=jnp.asarray(coupling.per_um),
                    bends=jnp.asarray(coupling.bend_length_um),
                    guide=guide_settings(optical_section(ir, instance.kind).mode),
                )
                instances[instance.name] = {
                    "component": f"coupler_{instance.name}",
                    "settings": {},
                }
                continue
            settings = {"coupling": instance.coupling_ratio}
        elif instance.kind == "electro_optic_line":
            line = PushPullLine(ir, instance)
            modulation = line.electrodes.modulation
            bound[f"line_{instance.name}"] = partial(
                electro_optic_line,
                length_um=instance.length_um,
                access_um=line.access_length(),
                voltage_v=instance.voltage_control.voltage_v,
                vpi_length_v_um=modulation.single_arm_vpi_length_v_cm * 1e4,
                access=guide_settings(line.access.mode),
                active=guide_settings(line.guide.mode),
                metal_loss=modulation.metal_loss_db_per_cm,
                wl0=modulation.reference_wavelength_um,
            )
            instances[instance.name] = {"component": f"line_{instance.name}", "settings": {}}
            continue
        else:
            mode = optical_section(ir, instance.kind).mode
            settings = {
                "length_um": instance.length_um,
                **guide_settings(mode),
            }
            if instance.kind == "phase_shifter":
                settings["phase_rad"] = instance.phase_control.phase_rad
        model = component(ir, instance.kind).model.name
        instances[instance.name] = {"component": model, "settings": settings}
    domains = {(i.name, p.name): p.domain for i in ir.netlist.instances for p in i.ports}
    netlist = {
        "instances": instances,
        "connections": {
            f"{edge.a.instance},{edge.a.port}": f"{edge.b.instance},{edge.b.port}"
            for edge in ir.netlist.connections
            if domains[(edge.a.instance, edge.a.port)] == "optical"
        },
        "ports": {
            name: f"{endpoint.instance},{endpoint.port}"
            for name, endpoint in ir.netlist.ports.items()
            if domains[(endpoint.instance, endpoint.port)] == "optical"
        },
    }
    splitting = component(ir, "ideal_coupler").splitting if couplers else None
    if splitting:
        bound["sampled_coupler"] = partial(
            sampled_coupler,
            at=jnp.asarray(splitting.wavelength_um),
            bar=jnp.asarray(splitting.bar),
            cross=jnp.asarray(splitting.cross),
        )
    model, _ = sax.circuit(
        netlist=netlist,
        models={
            "ideal_coupler": ideal_coupler,
            "waveguide": waveguide,
            "phase_shifter": phase_shifter,
            **bound,
        },
    )
    return model, list(ir.specification.port_order)


def simulate(ir: EngineeringIR) -> dict:
    model, ports = build_circuit(ir)
    spec = ir.specification
    wavelengths = np.linspace(
        spec.wavelength_nm - spec.sweep_span_nm / 2,
        spec.wavelength_nm + spec.sweep_span_nm / 2,
        spec.sweep_points,
    )
    scattering = model(wl=wavelengths / 1000)
    matrix = np.zeros((len(wavelengths), len(ports), len(ports)), dtype=complex)
    for (output_port, input_port), value in scattering.items():
        matrix[:, ports.index(output_port), ports.index(input_port)] = np.asarray(value)
    return {
        "schema_version": "3.0",
        "backend": "sax",
        "model_version": model_versions(ir),
        "wavelength_nm": wavelengths.tolist(),
        "ports": ports,
        "s_real": matrix.real.tolist(),
        "s_imag": matrix.imag.tolist(),
        "physical_calibration": "not_performed",
    }


def voltage_curves(ir: EngineeringIR, points: int = 41) -> list[dict]:
    """Light from the first port against the voltage on each line, at the design wavelength.

    From zero to twice the push-pull half-wave voltage, or as far as the model is valid.
    """
    model, ports = build_circuit(ir)
    source, *outputs = ports
    wavelength = ir.specification.wavelength_nm
    curves = []
    for instance in ir.netlist.instances:
        if instance.voltage_control is None:
            continue
        control = instance.voltage_control
        modulation = ir.technology.electrodes[control.electrodes].modulation
        half_wave = modulation.single_arm_vpi_length_v_cm * 1e4 / (2 * instance.length_um)
        bounds = component(ir, instance.kind).validity.parameters
        end = min(2 * half_wave, bounds["voltage_v"][1]) if "voltage_v" in bounds else 2 * half_wave
        volts = np.union1d(np.linspace(0, end, points), [control.voltage_v])
        found = model(wl=wavelength / 1000, **{instance.name: {"voltage_v": volts}})
        power = [
            np.broadcast_to(np.abs(np.asarray(found.get((port, source), 0))) ** 2, volts.shape)
            for port in outputs
        ]
        curves.append(
            {
                "instance": instance.name,
                "wavelength_nm": wavelength,
                "input_port": source,
                "output_ports": outputs,
                "voltage_v": volts.tolist(),
                "power": np.stack(power, axis=1).tolist(),
            }
        )
    return curves
