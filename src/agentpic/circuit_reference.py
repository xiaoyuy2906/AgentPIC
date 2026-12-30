"""Verification-only dense network elimination, independent of SAX and its models.

For b = S a, connected internal ports obey a_i = P b_i. Eliminating
internal waves gives S_ee + S_ei (I - P S_ii)^-1 P S_ie.
This reference checks ideal sampled responses, not electromagnetic calibration
or adequate sampling of every possible resonant network.
"""

import numpy as np
from scipy.special import ellipe

from agentpic.ir import EngineeringIR
from agentpic.pdk import component, coupled_length, coupled_share, optical_section


def line_access_length(ir: EngineeringIR, line) -> float:
    """Arc length of one guide from a port of a push-pull line to its uniform part.

    The guide follows two raised-cosine steps and a straight pad; each step of height h over a
    length l is ∫√(1 + (πh/2l)² sin²) and so a complete elliptic integral.
    """
    s = component(ir, "electro_optic_line").cell.settings
    uniform = (line.signal_width_um + line.gap_um) / 2
    pad = uniform * s["pad_signal_um"] / line.signal_width_um

    def step(height: float, length: float) -> float:
        return 2 * length / np.pi * ellipe(-((np.pi * height / (2 * length)) ** 2))

    return float(
        step(pad - s["port_pitch_um"] / 2, s["fan_out_um"])
        + s["pad_straight_um"]
        + step(pad - uniform, s["pad_taper_um"])
    )


def circuit_reference(ir: EngineeringIR, wavelengths: np.ndarray) -> np.ndarray:
    ports = [
        (instance.name, port.name)
        for instance in ir.netlist.instances
        for port in instance.ports
        if port.domain == "optical"
    ]
    indices = {port: index for index, port in enumerate(ports)}
    matrix = np.zeros((len(wavelengths), len(ports), len(ports)), dtype=complex)
    wl = wavelengths / 1000
    for instance in ir.netlist.instances:
        if instance.kind == "ideal_coupler":
            through, cross = (
                np.sqrt(1 - instance.coupling_ratio),
                1j * np.sqrt(instance.coupling_ratio),
            )
            sampled = component(ir, instance.kind).splitting
            if sampled:
                at = np.array(sampled.wavelength_um)
                k = np.clip(np.searchsorted(at, wl, side="right") - 1, 0, len(at) - 2)
                share = (wl - at[k]) / (at[k + 1] - at[k])
                bar, over = (
                    np.array(p)[k] * (1 - share) + np.array(p)[k + 1] * share
                    for p in (sampled.bar, sampled.cross)
                )
                through, cross = np.sqrt(bar), 1j * np.sqrt(over)
            coupling = component(ir, instance.kind).coupling
            if coupling:
                length = coupled_length(coupling, instance.coupling_ratio)
                share = coupled_share(coupling, length, wl)
                mode = optical_section(ir, instance.kind).mode
                wl0 = mode.reference_wavelength_um
                path = coupling.access_path_um + length
                index = mode.effective_index + (mode.effective_index - mode.group_index) * (
                    wl / wl0 - 1
                )
                delay = 10 ** (-mode.loss_db_per_cm * path / 2e5) * np.exp(
                    2j * np.pi * index * path / wl
                )
                # Past full transfer the amplitudes change sign; no drawable ratio gets there at
                # the design wavelength, but a longer wavelength can.
                k = [
                    np.interp(wl, coupling.wavelength_um, v)
                    for v in (coupling.per_um, coupling.bend_length_um)
                ]
                sign = np.where(k[0] * (length + k[1]) > np.pi / 2, -1, 1)
                through, cross = (
                    sign * np.sqrt(1 - share) * delay,
                    1j * np.sqrt(share) * delay,
                )
            pairs = [
                ("o1", "o4", through),
                ("o2", "o3", through),
                ("o1", "o3", cross),
                ("o2", "o4", cross),
            ]
        elif instance.kind == "electro_optic_line":
            line = ir.technology.electrodes[instance.voltage_control.electrodes]
            total, decay = 0.0, 0.0
            for section, length in (
                (optical_section(ir, instance.kind), 2 * line_access_length(ir, line)),
                (ir.technology.cross_sections[line.cross_section], instance.length_um),
            ):
                m = section.mode
                detuning = wl / m.reference_wavelength_um - 1
                index = m.effective_index + (m.effective_index - m.group_index) * detuning
                total = total + 2 * np.pi * index * length / wl
                decay += m.loss_db_per_cm * length / 1e4
            decay += line.modulation.metal_loss_db_per_cm * instance.length_um / 1e4
            drive = instance.voltage_control.voltage_v * instance.length_um / 1e4
            shift = np.pi * drive / line.modulation.single_arm_vpi_length_v_cm
            shift = shift * line.modulation.reference_wavelength_um / wl
            pairs = [
                ("o2", "o3", 10 ** (-decay / 20) * np.exp(1j * (total + shift))),
                ("o1", "o4", 10 ** (-decay / 20) * np.exp(1j * (total - shift))),
            ]
        else:
            mode = optical_section(ir, instance.kind).mode
            wl0 = mode.reference_wavelength_um
            index = mode.effective_index + (mode.effective_index - mode.group_index) * (
                wl / wl0 - 1
            )
            phase = (
                instance.phase_control.phase_rad * wl0 / wl
                if instance.phase_control is not None
                else 0
            )
            amplitude = 10 ** (-mode.loss_db_per_cm * instance.length_um / 1e4 / 20)
            propagation = amplitude * np.exp(
                1j * (2 * np.pi * index * instance.length_um / wl + phase)
            )
            pairs = [("o1", "o2", propagation)]
        for left, right, value in pairs:
            a, b = indices[(instance.name, left)], indices[(instance.name, right)]
            matrix[:, a, b] = matrix[:, b, a] = value
    external = [
        indices[(ir.netlist.ports[name].instance, ir.netlist.ports[name].port)]
        for name in ir.specification.port_order
    ]
    internal = [i for i in range(len(ports)) if i not in external]
    see = matrix[:, external][:, :, external]
    if not internal:
        return see
    internal_indices = {ports[index]: local for local, index in enumerate(internal)}
    permutation = np.zeros((len(internal), len(internal)))
    for edge in ir.netlist.connections:
        left, right = (edge.a.instance, edge.a.port), (edge.b.instance, edge.b.port)
        if left not in indices:  # Electrical connections are outside this optical reference.
            continue
        a, b = internal_indices[left], internal_indices[right]
        permutation[a, b] = permutation[b, a] = 1
    sii = matrix[:, internal][:, :, internal]
    sie = matrix[:, internal][:, :, external]
    sei = matrix[:, external][:, :, internal]
    internal_waves = np.linalg.solve(np.eye(len(internal)) - permutation @ sii, permutation @ sie)
    return see + sei @ internal_waves
