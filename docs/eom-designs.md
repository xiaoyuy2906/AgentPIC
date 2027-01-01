# Electro-optic modulator designs

Lithium niobate comes first; [lithium tantalate](#lithium-tantalate) follows.

Push-pull Mach-Zehnder modulators on 400 nm x-cut thin-film lithium niobate, using the public Luxtelligence stack (`pdks/lnoi400.json`). All use the 2.5 µm ridge and differ in their electrodes. Values at 1550 nm come from the evidence files `pdks/lnoi400.<electrodes>.modulation.json`; they are simulations, not measurements.

Cross-sections to scale, with simulated light and field: [lithium niobate](images/cross-section-lnoi400.en.png), [lithium tantalate](images/cross-section-ltoi300.en.png). Redraw them with `uv run --group em python scripts/cross_section_figure.py ltoi300 cpw_22_6`.

| Electrodes | Signal / gap (µm) | Push-pull VπL (V·cm) | Impedance at 50 GHz (Ω) | Optical metal loss (dB/cm) | Purpose |
|---|---|---|---|---|---|
| `cpw_10_4` | 10 / 4 | 2.80 | 57.4 | 7 × 10⁻⁵ | Foundry default, reference |
| `cpw_15_4` | 15 / 4 | 2.79 | 51.2 | 7 × 10⁻⁵ | **Recommended**: 50 Ω match, highest bandwidth |
| `cpw_10_3` | 10 / 3 | 2.45 | 52.3 | 9 × 10⁻⁴ | Lowest drive voltage |

Vπ and 3 dB electro-optic bandwidth against electrode length, for the uniform line ended in its own impedance:

| Length (mm) | `cpw_10_4` | `cpw_15_4` | `cpw_10_3` |
|---|---|---|---|
| 5 | 5.61 V, 51 GHz | 5.57 V, 55 GHz | 4.89 V, 47 GHz |
| 7.5 | 3.74 V, 32 GHz | 3.72 V, 35 GHz | 3.26 V, 29 GHz |
| 10 | 2.80 V, 23 GHz | 2.79 V, 25 GHz | 2.45 V, 21 GHz |
| 15 | 1.87 V, 14 GHz | 1.86 V, 15 GHz | 1.63 V, 12 GHz |
| 20 | 1.40 V, 9.5 GHz | 1.39 V, 10.5 GHz | 1.22 V, 8 GHz |

## Complete modulators

| Design | Electrodes, length | Vπ | Bandwidth, 50 Ω ends | Guide loss / with couplers | Chip length |
|---|---|---|---|---|---|
| `designs/mzm.json` | `cpw_15_4`, 10 mm | 2.79 V | 24 GHz | 0.22 / 0.49 dB | 11.2 mm |
| `designs/mzm_low_voltage.json` | `cpw_10_3`, 15 mm | 1.63 V | 12 GHz | 0.32 / 0.59 dB | 16.2 mm |

Each is a foundry 2×2 MMI, a GSG line with a guide in each gap, probe pads at both ends, and a second MMI. The checked-in voltage is half of Vπ, so the light splits evenly between `out0` and `out1`; at 0 V it leaves at `out1`, at Vπ at `out0`. `modulator()` in `designs/templates.ts` takes other electrodes, lengths and voltages.

    pnpm agentpic design designs/mzm.json

Bandwidth comes from the [frequency response](#frequency-response) of the drawn electrodes; the optical circuit is simulated at a steady voltage. The couplers carry their [simulated loss](#the-niobate-22-coupler). The arms are equal, so extinction in the simulation is perfect and says nothing about a fabricated device. Modulation under the pads and tapers is left out. The pads taper along a curve, where the foundry's taper is straight.

### The niobate 2×2 coupler

The foundry's `mmi2x2optimized1550`, simulated in 3D with FDTDX (`scripts/coupler_simulation.py`, results in `docs/data/lnoi400_2x2.simulation.json`). Loss of one coupler in dB:

| Layers across the film | 1530 nm | 1550 nm | 1570 nm |
|---|---|---|---|
| 8 | 0.127 | 0.179 | 0.296 |
| 10 | 0.114 | 0.132 | 0.217 |
| **11 (used here)** | 0.116 | 0.134 | 0.219 |
| Foundry's own fit | 0.098 | 0.101 | 0.170 |

Eight layers were not enough: the result moved by up to 0.08 dB at ten, and by 0.002 dB from ten to eleven. At 1550 nm the outputs carry 0.494 and 0.475 of the input. The crystal has one index along the light's field and another across it, and the simulation uses both; each is the value at 1550 nm for every wavelength. The outputs are taken in quadrature and reflection is not simulated.

## Agreement with other sources for `cpw_10_4`

| Quantity | AgentPIC | Other | Source |
|---|---|---|---|
| Push-pull VπL (V·cm) | 2.80 | 2.74 | PhotonForge simulation |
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

## Lithium tantalate

The same modulator on Luxtelligence's 300 nm x-cut lithium tantalate stack (`pdks/ltoi300.json`: 180 nm ridge on 120 nm slab, 70° walls). Its first metal touches the slab.

| Electrodes | Signal / gap (µm) | Push-pull VπL (V·cm) | Impedance at 50 GHz (Ω) | Microwave / optical group index | Optical metal loss (dB/cm) | Status |
|---|---|---|---|---|---|---|
| `cpw_22_6` | 22 / 6 | 3.27 | 48.8 | 2.04 / 2.12 | 0.26 | **Recommended** |
| `cpw_15_5p85` | 15 / 5.85 | 3.17 | 53.4 | 2.04 / 2.12 | 0.42 | Found by search for 73 GHz |
| `cpw_16_5p5` | 16 / 5.5 | 2.94 | 51.3 | 2.05 / 2.12 | about 1.4 | Foundry default; refused, metal loss not converged to 0.05 dB/cm |

| Design | Electrodes, length | Vπ | Bandwidth, 50 Ω ends | Guide loss / with couplers | Chip length |
|---|---|---|---|---|---|
| `designs/mzm_ltoi.json` | `cpw_22_6`, 10 mm | 3.27 V | 56 GHz | 0.50 / 0.70 dB | 11.2 mm |
| `designs/mzm_ltoi_100g.json` | `cpw_15_5p85`, 8.5 mm | 3.73 V | 73 GHz | 0.58 / 0.77 dB | 9.7 mm |
| `designs/mzm_ltoi_fast.json` | `cpw_22_6`, 5 mm | 6.53 V | 135 GHz | 0.27 / 0.47 dB | 6.2 mm |

Against `mzm` on lithium niobate at the same 10 mm, tantalate needs 17 % more voltage for about 2.3 times the bandwidth. The gain comes from velocity matching: the microwave index lies 0.08 below the optical group index instead of 0.35. That follows from the two stacks (thinner film, metal on the slab) as much as from the crystals.

### The 2×2 coupler

The foundry's `mmi2x2_cband`, simulated in 3D with FDTDX (`scripts/coupler_simulation.py`, results in `docs/data/ltoi300_2x2.simulation.json`). Loss of one coupler in dB:

| Multimode length | Grid | 1530 nm | 1550 nm | 1570 nm |
|---|---|---|---|---|
| 67.5 µm (foundry cell) | 60 nm | 0.63 | 0.39 | 0.24 |
|  | 50 nm | 0.64 | 0.41 | 0.25 |
|  | Foundry's own simulation | 0.70 | 0.45 | 0.27 |
| **69.5 µm (used here)** | 60 nm | 0.15 | 0.09 | 0.11 |
|  | 50 nm | 0.16 | 0.10 | 0.10 |

The designs use the 50 nm result; verification refuses it if the PDK, the drawn cell and this file disagree, or if the two grids differ by more than 0.05 dB. At 1550 nm the outputs carry 0.500 and 0.478 of the input. That imbalance alone would limit extinction to about 33 dB; a fabricated device will be worse.

One refractive index stands for the film at every wavelength and direction, the outputs are taken in quadrature, and reflection is not simulated. No second solver has checked this cell; the agreement with the foundry's simulation at 67.5 µm is the only outside comparison. The longer cell has not been fabricated, and an error of a micrometre in the best length would cost a few tenths of a dB.

Agreement with other sources:

| Quantity | AgentPIC | Other | Source |
|---|---|---|---|
| VπL of `cpw_16_5p5` (V·cm) | 2.94 | 2.8 | Foundry compact model (`ltoi300/models.py`) |
| VπL of a published 600 nm device (V·cm) | within 10 % | 2.8 | Measured, [arXiv:2407.16324](https://arxiv.org/abs/2407.16324) |
| Its microwave index at 50 GHz | within 4 % | 2.22 | Measured, same paper |
| Effective index of the 2.5 µm / 0.9 µm ridge | 1.748 / 1.680 | 1.75 / 1.70 | Foundry compact model |

Limits particular to this process:

- The metal and its thickness are assumed (0.8 µm of gold); the foundry does not publish them. Optical metal loss depends strongly on the gap and on this assumption, and the foundry's model gives 0.2 dB/cm in total for its 5.5 µm gap.
- r33 = 30.3 pm/V is the clamped value at 633 nm, the same convention as for lithium niobate. The unclamped value measured at 1558 nm, 27.1 pm/V, would raise Vπ by 12 %.
- The line's own grounds are 50 µm wide; at the pads they widen to 100 µm so that a probe can land. Pads are drawn in the first metal; the foundry's own cells use a second one. Absorption under the pads and tapers is left out.
- A bandwidth above 100 GHz is an extrapolation of a quasi-static model without dielectric or radiation loss.

## Frequency response

`src/agentpic/frequency_response.py` treats the drawn electrodes as short lines in cascade: pad, taper, uniform line, taper, pad, between a source and a load. Impedance, microwave index, conductor loss and phase per volt are solved on nine cross-sections along the taper. Skin-effect and direct-current resistance of the metal add as a root sum of squares; the length tables above leave the latter out. The phase is integrated along the light's path over the forward and the reflected wave.

![Simulated electro-optic response](images/mzm-frequency-response.png)

3 dB bandwidth in GHz, each curve relative to its own low-frequency response:

| Design | Uniform line, matched ends | With pads, 50 Ω load | With pads, 45 Ω load | With pads, 40 Ω load | Highest reflection to 67 GHz (50 Ω) |
|---|---|---|---|---|---|
| `mzm` | 23.9 | **24.2** | 27.4 | 30.6 | −15.2 dB |
| `mzm_low_voltage` | 10.1 | **11.8** | 14.2 | 16.4 | −10.8 dB |
| `mzm_ltoi` | 61.6 | **55.7** | 67.9 | 80.7 | −16.8 dB |
| `mzm_ltoi_100g` | 68.8 | **73.4** | 85.9 | 99.8 | −15.2 dB |
| `mzm_ltoi_fast` | 153 | **135** | 156 | 178 | −21.0 dB |

A lower load flattens the curve by lowering its start: from a 50 Ω source, 45 Ω gives 5 % and 40 Ω gives 11 % less voltage at low frequency, so Vπ seen by the driver rises by as much. Pads and tapers would add 2 to 5 % to the steady phase; the quoted Vπ leaves that out.

Twice the stations, three times the slices or finer meshes move the 50 Ω bandwidth of `mzm_ltoi_100g` by less than 0.1 %. The model reproduces the closed form of a matched line, conserves power without loss, and agrees with direct integration of a standing wave. Left out: dielectric and radiation loss, the probe, and three-dimensional fields where the pads end. Full curves are in `docs/data/<design>.frequency.json`:

    uv run --group em python -m agentpic.frequency_response runs/<run>

## Search for electrodes

`src/agentpic/optimize_line.py` looks for the lowest half-wave voltage that meets a goal file. `goals/ltoi_100_gbaud.json` asks for 73 GHz between 50 Ω ends, reflection below −15 dB and at most 0.6 dB of line loss. 73 GHz is 0.73 of the symbol rate, the ratio used for 50 GBd PAM-4 in [arXiv:2606.00915](https://arxiv.org/abs/2606.00915).

    uv run --group em python -m agentpic.optimize_line goals/ltoi_100_gbaud.json

Each round proposes signal widths and gaps around the best so far. The TypeScript core parses and compiles every candidate; what it rejects is recorded and never simulated. The length is the longest that meets the goal. The winner is solved again on a finer mesh with its drawn pads. It is only a proposal: `cpw_15_5p85` entered the PDK through `characterize_modulator` and all seven of its criteria. The journal is in `docs/data/ltoi_100_gbaud.search.json`.

The first search exploited the evaluation: it chose an 8 µm signal with about 33 Ω of direct-current resistance, which the model ignored, and a 61 Ω impedance, which the goal did not forbid. The resistance is now in the model and the reflection in the goal.

A second goal, `goals/ltoi_low_voltage.json`, asks for 40 GHz with the same reflection and at most 1 dB of line loss. The search found a 20.5 µm signal line with a 5.85 µm gap: 2.57 V at 12.35 mm. `cpw_15_5p85` meets that goal only up to 8.95 mm and 3.54 V, because longer lines reflect more than −15 dB. Its voltage per length is the same, and without the limit on reflection it is the faster of the two. The new line is a proposal and not in the PDK.

The optimum sits close to the metal, where absorption changes quickly: 0.42 dB/cm at a 5.85 µm gap, 0.26 at 6 µm. It depends on the assumed gold.

## Foundry design-rule check

All five modulators pass Luxtelligence's KLayout runsets, version 2.0, with no violation (18 rules for lithium niobate, 46 for lithium tantalate) once placed in a die outline. The runsets are available from the foundry on request and are not in this repository:

    uv run python scripts/drc.py LT_PRO_ltoi300.lydrc runs/<run>/design.gds

Passing covers sizes, spacings and the die outline. It says nothing about performance and is not a foundry sign-off.

## Limits

- Bandwidth assumes a line ended in its own impedance and driven from a matched source, and bulk gold; the foundry does not name its metal. Dielectric loss, radiation, pads, tapers and roughness are left out, so it is optimistic.
- Bandwidth is limited by conductor loss and by the microwave index (1.85) lying below the optical group index (2.21). The foundry's T-rail electrodes slow the microwave to close that gap; they are periodic in length and need a three-dimensional model.
- The rule limits in the PDK are assumptions; the foundry's runset is checked separately, as above.

Reproduce with `uv run --group em python -m agentpic.characterize_modulator lnoi400 cpw_15_4`.
