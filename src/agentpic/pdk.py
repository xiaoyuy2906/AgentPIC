"""Read process facts from the PDK data carried in the Engineering IR."""

from agentpic.ir import EngineeringIR


def component(ir: EngineeringIR, kind: str):
    return ir.technology.components[kind]


def optical_section(ir: EngineeringIR, kind: str = "waveguide"):
    """The cross-section a component kind is drawn and modelled with."""
    return ir.technology.cross_sections[component(ir, kind).cell.cross_section]


def actuator_section(ir: EngineeringIR):
    return ir.technology.cross_sections[component(ir, "phase_shifter").cell.actuator_cross_section]


FIXED_CELLS = ("ideal_coupler", "electro_optic_line")


def electrode_layers(ir: EngineeringIR) -> list[tuple[int, int]]:
    """Layers of the electrodes that the circuit's electro-optic lines use."""
    names = {i.voltage_control.electrodes for i in ir.netlist.instances if i.voltage_control}
    return sorted({layer(ir, ir.technology.electrodes[n]) for n in names})


def layer(ir: EngineeringIR, section) -> tuple[int, int]:
    return tuple(ir.technology.layers[section.layer])
