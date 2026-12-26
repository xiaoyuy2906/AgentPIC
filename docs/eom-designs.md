# Electro-optic modulator designs

Push-pull Mach-Zehnder modulators on 400 nm x-cut thin-film lithium niobate, using the public Luxtelligence stack (`pdks/lnoi400.json`). All use the 2.5 µm ridge and differ in their electrodes. Values at 1550 nm come from the evidence files `pdks/lnoi400.<electrodes>.modulation.json`; they are simulations, not measurements.

| Electrodes | Signal / gap (µm) | Push-pull VπL (V·cm) | Impedance at 50 GHz (Ω) | Optical metal loss (dB/cm) | Purpose |
|---|---|---|---|---|---|
| `cpw_10_4` | 10 / 4 | 2.81 | 57.4 | 7 × 10⁻⁵ | Foundry default, reference |
| `cpw_15_4` | 15 / 4 | 2.79 | 51.2 | 7 × 10⁻⁵ | **Recommended**: 50 Ω match, highest bandwidth |
| `cpw_10_3` | 10 / 3 | 2.45 | 52.3 | 9 × 10⁻⁴ | Lowest drive voltage |

Vπ and 3 dB electro-optic bandwidth against electrode length:

| Length (mm) | `cpw_10_4` | `cpw_15_4` | `cpw_10_3` |
|---|---|---|---|
| 5 | 5.61 V, 51 GHz | 5.58 V, 55 GHz | 4.90 V, 48 GHz |
| 7.5 | 3.74 V, 32 GHz | 3.72 V, 35 GHz | 3.26 V, 29 GHz |
| 10 | 2.81 V, 23 GHz | 2.79 V, 25 GHz | 2.45 V, 21 GHz |
| 15 | 1.87 V, 14 GHz | 1.86 V, 15 GHz | 1.63 V, 12 GHz |
| 20 | 1.40 V, 9.5 GHz | 1.39 V, 10.5 GHz | 1.22 V, 8 GHz |

## Complete modulators

| Design | Electrodes, length | Vπ | Bandwidth estimate | Insertion loss | Chip length |
|---|---|---|---|---|---|
| `designs/mzm.json` | `cpw_15_4`, 10 mm | 2.79 V | 25 GHz | 0.22 dB | 11.2 mm |
| `designs/mzm_low_voltage.json` | `cpw_10_3`, 15 mm | 1.63 V | 12 GHz | 0.32 dB | 16.2 mm |

Each is a foundry 2×2 MMI, a GSG line with a guide in each gap, probe pads at both ends, and a second MMI. The checked-in voltage is half of Vπ, so the light splits evenly between `out0` and `out1`; at 0 V it leaves at `out1`, at Vπ at `out0`. `modulator()` in `designs/templates.ts` takes other electrodes, lengths and voltages.

    pnpm agentpic design designs/mzm.json

Bandwidth is the cross-section estimate above, not a circuit result: the circuit is simulated at a steady voltage. Insertion loss is guide loss only; the MMIs are ideal here, and the foundry's fit puts each at about 0.1 dB. The arms are equal, so extinction in the simulation is perfect and says nothing about a fabricated device. Modulation under the pads and tapers is left out. The pads taper along a curve, where the foundry's taper is straight.

## Agreement with other sources for `cpw_10_4`

| Quantity | AgentPIC | Other | Source |
|---|---|---|---|
| Push-pull VπL (V·cm) | 2.81 | 2.74 | PhotonForge simulation |
|  |  | 3.3 | Foundry compact model (`lnoi400/models.py`) |
|  |  | 3.4 | Foundry measurement, as reported by PhotonForge |
| Line impedance at 65 GHz (Ω) | 57 | 55.6 | Foundry measurement, as reported by PhotonForge |
| Microwave index at 65 GHz | 1.84 | about 1.88 | Foundry measurement, as reported by PhotonForge |
| Optical effective / group index | 1.847 / 2.207 | 1.85 / 2.21 | Foundry compact model |

PhotonForge figures are from its [EO-MZM example](https://docs.flexcompute.com/projects/photonforge/en/latest/examples/EO-MZM.html). **Expect a fabricated Vπ about 20 % above the tables**: both simulations lie below the foundry's value.

## Sensitivity to the etched shape

`cpw_15_4` with the ridge changed one parameter at a time from 77° walls, 0.20 µm etch and 2.5 µm top width. All values are in `docs/data/lnoi400-rib-sweep.csv`; reproduce with `uv run --group em python scripts/rib_sweep.py`.

Sidewall angle, with the top width fixed as drawn:

| Angle (°) | Ridge bottom (µm) | n_eff | n_g | Vπ at 10 mm (V) | Change | Z at 50 GHz (Ω) | Bandwidth at 10 mm (GHz) |
|---|---|---|---|---|---|---|---|
| 60 | 2.731 | 1.84811 | 2.2074 | 2.777 | -0.40 % | 51.15 | 24.8 |
| 65 | 2.687 | 1.84784 | 2.2076 | 2.781 | -0.27 % | 51.15 | 24.8 |
| 70 | 2.646 | 1.84757 | 2.2077 | 2.784 | -0.16 % | 51.16 | 24.8 |
| 75 | 2.607 | 1.84731 | 2.2079 | 2.787 | -0.04 % | 51.17 | 24.8 |
| 77 | 2.592 | 1.84721 | 2.2080 | 2.788 | +0.00 % | 51.17 | 24.8 |
| 80 | 2.571 | 1.84706 | 2.2080 | 2.790 | +0.06 % | 51.17 | 24.8 |
| 85 | 2.535 | 1.84680 | 2.2082 | 2.793 | +0.15 % | 51.18 | 24.7 |
| 90 | 2.500 | 1.84656 | 2.2083 | 2.797 | +0.30 % | 51.18 | 24.7 |

Etch depth:

| Etch (µm) | Ridge bottom (µm) | n_eff | n_g | Vπ at 10 mm (V) | Change | Z at 50 GHz (Ω) | Bandwidth at 10 mm (GHz) |
|---|---|---|---|---|---|---|---|
| 0.18 | 2.583 | 1.84771 | 2.2071 | 2.743 | -1.62 % | 51.06 | 25.0 |
| 0.19 | 2.588 | 1.84744 | 2.2076 | 2.765 | -0.82 % | 51.11 | 24.9 |
| 0.21 | 2.597 | 1.84698 | 2.2083 | 2.812 | +0.84 % | 51.22 | 24.7 |
| 0.22 | 2.602 | 1.84679 | 2.2087 | 2.836 | +1.72 % | 51.28 | 24.6 |

Top width:

| Top width (µm) | Ridge bottom (µm) | n_eff | n_g | Vπ at 10 mm (V) | Change | Z at 50 GHz (Ω) | Bandwidth at 10 mm (GHz) |
|---|---|---|---|---|---|---|---|
| 2.3 | 2.392 | 1.84458 | 2.2096 | 2.822 | +1.22 % | 51.22 | 24.6 |
| 2.4 | 2.492 | 1.84596 | 2.2088 | 2.804 | +0.57 % | 51.20 | 24.7 |
| 2.6 | 2.692 | 1.84833 | 2.2072 | 2.772 | -0.57 % | 51.14 | 24.8 |
| 2.7 | 2.792 | 1.84935 | 2.2065 | 2.759 | -1.06 % | 51.11 | 24.9 |

The angle hardly matters here: from 60° to 90° Vπ moves by 0.7 % in total, and by under 0.1 % when the width at half height is held instead of the top, so most of the effect is the change of mean width. Etch depth matters most, at about 0.8 % per 10 nm. Repeating 60°, 77° and 90° on finer meshes moves Vπ by at most 0.04 %. Walls are straight; roughness, and so the change of scattering loss with angle, is not simulated.

## Limits

- Bandwidth assumes a line ended in its own impedance and driven from a matched source, and bulk gold; the foundry does not name its metal. Dielectric loss, radiation, pads, tapers and roughness are left out, so it is optimistic.
- Bandwidth is limited by conductor loss and by the microwave index (1.85) lying below the optical group index (2.21). The foundry's T-rail electrodes slow the microwave to close that gap; they are periodic in length and need a three-dimensional model.
- A 3 µm gap is not known to be allowed by the foundry.

- The rule limits in the PDK are not a foundry deck, and the layout has not had foundry design-rule checking.

Reproduce with `uv run --group em python -m agentpic.characterize_modulator lnoi400 cpw_15_4`.
