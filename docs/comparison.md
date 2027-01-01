# Comparison with related projects

**English** | [简体中文](comparison.zh-CN.md)

Read from the papers and public repositories in December 2026. Corrections are welcome as issues. What the sources do not say is marked "not stated".

## Tools

| | AgentPIC | [autophotonicdesign](https://github.com/flexcompute/autophotonicdesign) ([paper](https://arxiv.org/abs/2606.00915)) | [VortexChat](https://arxiv.org/abs/2608.20688) | [RSI-Chip](https://github.com/RSI-Labs/RSI-Chip) |
|---|---|---|---|---|
| Field | Photonic devices and circuits | Photonic devices and circuits | Terahertz vortex-beam devices | Electronic chips |
| What the agent writes | JSON design | Python script | Tool calls as JSON messages | SystemVerilog or SPICE |
| Check before simulation | Zod schema, then compiler | Design-rule check and layout preview | Fabrication limits in the optimizer | Compiler that rejects unsupported constructs |
| Solver | Local, open tools | Tidy3D, a paid cloud service | Full-wave simulation | Its own engines |
| Agent improves the design by itself | Modulator electrodes and simple planar shapes | **Yes, many device types** | **Yes** | Not its focus |
| 3D device simulation in the loop | Yes, local, for planar shapes | **Yes** | **Yes** | Not applicable |
| Fabricated and measured | No | Not stated for the new designs | **Yes, one device** | Not stated |
| License | MIT | MIT | Not stated | None found |

## Modulators

Both columns are simulations. The materials, wavelengths and targets differ, so this compares two results, not two tools on one task.

| | AgentPIC `mzm_ltoi_100g` | Flexcompute transmitter |
|---|---|---|
| Material, wavelength | Thin-film lithium tantalate, 1550 nm | Silicon PN junction, 1310 nm |
| Bandwidth target | 73 GHz | 36.5 GHz |
| Bandwidth reached | **73 GHz** | 22 GHz at 0 V, 35 GHz at 1.25 V bias |
| VπL per arm | 6.34 V·cm | **1.19 V·cm** |
| Optical loss of the phase shifter | **0.6 dB/cm** | 3.1 dB/cm |
| Electrode length | 8.5 mm | **1.5 mm** |
| Impedance | 51.9 Ω | 48.9 Ω |
| Layout rules | Luxtelligence KLayout deck, 0 violations | SiEPIC EBeam KLayout deck, 0 violations |
| Scope | One modulator, couplers simulated in 3D | **A whole transmitter with splitters and grating couplers** |

Lithium tantalate gives bandwidth and low loss; silicon gives a much shorter device and a lower voltage-length product. The tantalate figures leave out dielectric loss and probes and assume the electrode metal, see [eom-designs.md](eom-designs.md).

## A tool from another field: AgentCAD

[AgentCAD](https://github.com/lizaixi01/AgentCAD) lets an agent draw and edit mechanical 2D drawings (DXF). It does not overlap with AgentPIC, but it solves the same problem of giving an agent a reliable tool. Read in December 2026 from its code and documents, not run.

| | AgentPIC | AgentCAD |
|---|---|---|
| Checks the physics of what was drawn | **Optical simulation of every design** | Not found |
| Agent improves its own design programs, judged on unseen tasks | **Yes, see [challenges](../challenges/README.md)** | Not found |
| Earlier versions: list, compare, bring back | Yes, per run | **Yes, per single edit, with undo** |
| Follow the agent in a browser | A page of designs and reports | **The drawing itself, live** |
| Installing | Command line | **Installer with a graphical setup** |
| Measured against the same agent without the tool | Not yet | **Yes, with losses published** |

The version history and the live page in AgentPIC were added after this comparison. The largest gap left is the last row: nobody has yet measured whether an agent designs better with AgentPIC than without it.

## What this says about AgentPIC

- **Ahead:** a strict schema and compiler in front of every simulation, no paid service, sourced process values, and acceptance criteria fixed in code.
- **Behind:** the number of device types, complete systems, and fabricated chips.
