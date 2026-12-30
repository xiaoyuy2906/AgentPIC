# Instructions for AI agents

People describe a photonic device in plain words, in any language. You write the JSON, run it and explain the result. **Never ask a person to write or edit JSON.**

## From a request to a design

1. Pick the nearest starting file from the table below and read it.
2. Write your version to `my-designs/<name>.json`, with a new `name`. Do not edit `designs/`; those files are generated.
3. Run `pnpm --silent agentpic design my-designs/<name>.json`. It checks, simulates, draws and verifies, usually in one or two minutes with nothing shown until the end, and prints a summary.
4. If it is refused or a check fails, read the reason, change the design and run again. Never weaken a check or edit `core/`, `src/` or `pdks/` to make a design pass.
5. Reply in the person's language and plain words: what you designed, the key numbers, and the path of `report.html`. Report only numbers from the run's files, from a command named here, or from this repository's docs (then say that they belong to a stored design), and pass on every line marked NOTE.

Always say that the results are simulated, not measured. If something was not computed, say so.

## Components and where to start

| Request | Start from |
|---|---|
| Electro-optic modulator or voltage switch | `designs/mzm_ltoi_100g.json` (lithium tantalate), `designs/mzm.json` (lithium niobate), `designs/mzm_low_voltage.json` (lithium niobate, below 2 V) |
| Interferometer or wavelength filter | `designs/mzi.json`; with a target `designs/mzi_target.json` |
| Tunable interferometer | `designs/mzi_tunable.json` (you set the phase; the run gives the heater power for it, see heaters below) |
| Separate or combine two wavelengths (WDM) | `designs/wdm_2ch.json`: 1540 nm leaves at `out0`, 1560 nm at `out1`. See two wavelengths below |
| Several filter stages | `designs/mzi_cascade.json`, `designs/mzi_cascade_target.json` |
| Ring resonator or add-drop filter | `designs/ring.json`; resonance at a wavelength `designs/ring_target.json`, which works only while its tuning section is held at the printed phase. Say so. See rings below. |
| Split light in a chosen ratio | `designs/power_split.json`: `coupling_ratio` is the share that leaves at `out1`, the rest leaves at `out0`. The ratio drifts with wavelength; for an even split over 1500–1600 nm use the 1×2 splitter below |
| Waveguide route | `designs/waveguide_chain.json` |
| Something new made of these parts | combine couplers, waveguides, phase shifters and electro-optic lines in one `circuit` |
| Waveguide crossing or 1×2 splitter shape | copy `goals/soi_crossing.json` or `goals/soi_1x2_broadband.json`; see below |

**Crossing or splitter, by default:** give the finished one at once, in seconds, and say that it is a stock example in generic silicon, not made for this request:

    pnpm --silent agentpic shape-layout goals/soi_crossing.json docs/data/soi_crossing.search.json
    pnpm --silent agentpic shape-layout goals/soi_1x2_broadband.json docs/data/soi_1x2_broadband.search.json

The second is a 50/50 splitter for 1500–1600 nm.

Say whether the goal was met or missed, and that the layer numbers belong to no foundry. Then offer a search for a shape of their own.

**A new shape** is searched with 3D simulation: `uv sync --group em` once, then `uv run --group em python -m agentpic.optimize_shape my-designs/<goal>.json --write my-designs/<goal>.search.json`. Warn the person first: a search runs dozens of 3D simulations and can take hours. Then write the layout and the report: `pnpm --silent agentpic shape-layout my-designs/<goal>.json my-designs/<goal>.search.json`.

For light from a fibre, only the width of the tip at the chip's edge can be found so far: copy `goals/ltoi_fibre_tip.json`, set the spot size (`mode_field_diameter_um`), then `uv run --group em python -m agentpic.fibre_tip my-designs/<goal>.json`. It takes about a minute. Say that the taper behind the tip and the reflection at the edge are not included.

## Rings and interferometers

The demonstration process `sin_demo_v1` draws each coupler as two guides side by side, as long as `coupling_ratio` needs, and the run checks the drawn length. Say that this process belongs to no foundry.

- `coupling_ratio` can be 0.07 to 0.98. It holds at 1550 nm; a 0.5 coupler gives about 0.39 at 1500 nm and 0.62 at 1600 nm, and the simulation includes this.
- `coupling_ratio` of a ring's couplers sets its sharpness: 0.5 gives broad peaks and lets about 11 % through between them, 0.1 gives peaks about seven times narrower and lets about 0.3 % through.
- A longer ring puts the peaks closer together.
- If `spectral_sampling` fails, the peaks are too narrow for the wavelength steps: raise `sweep_points` or lower `sweep_span_nm`.

## Two wavelengths

For wavelengths a and b in µm, both within 1.5–1.6 µm, change `designs/wdm_2ch.json`:

- Extra length of the upper arm in µm: D = a · b / (2 · 2.055 · |b − a|). Write it in three places: `top_arm` `length_um` = 800 + D, its route's `dy_um` = 150 + D / 2, and the `length_difference` constraint = D.
- Set the two `targets`, and a sweep that contains both wavelengths as sample points.
- The run finds the heater's phase φ. If it is not near 0, move that phase into the length: add 0.946 · φ / 2π to D, or, if φ is above π, subtract 0.946 · (1 − φ / 2π). Set `max_phase_rad` to 3.1416, so that the search does not pick a whole turn, and run again; the heater then needs almost no power.
- `power_tolerance` is the share of light that may go wrong at each target: 0.01 for wavelengths 20 nm apart. At 40 nm the couplers drift too far for that; use 0.02 and tell the person.
- Pass on that a made chip needs the heater to correct small errors, and that the channels are narrow: 5 nm away from its centre, about 15 % of the light takes the wrong output in the stored example.

## Heaters

A `phase_shifter` is a guide under a heater. The design states the phase, `phase_rad`; the run prints the heater's power and how much hotter than the chip it gets. The voltage is not computed.

- The power depends on the phase only: 145.5 mW for π in `sin_demo_v1`. A longer heater, `active_length_um`, needs the same power but stays cooler.
- If a NOTE says that the heater is too hot, lengthen it as the NOTE says. It must fit on the longest straight piece of its guide; if not, lengthen that piece in the layout.
- Say that the heater's stack is an assumption, and the result a simulation.

## Modulators

- `length_um` of the `electro_optic_line`: a longer line needs less voltage and has less bandwidth. The switching voltage is Vπ = VπL / length, printed as `voltage to switch`:

  | Material | `electrodes` | VπL |
  |---|---|---|
  | Lithium tantalate | `cpw_22_6` | 3.27 V·cm |
  | Lithium tantalate | `cpw_15_5p85` | 3.17 V·cm |
  | Lithium niobate | `cpw_10_4` | 2.80 V·cm |
  | Lithium niobate | `cpw_15_4` | 2.79 V·cm |
  | Lithium niobate | `cpw_10_3` | 2.45 V·cm |

  Aim lower than asked, because a made device is expected to need more: 12 % for lithium tantalate, 20 % for lithium niobate (`docs/eom-designs.md`).

  Example: below 3 V with `cpw_15_5p85`. 3 / 1.12 = 2.7 V, so length = VπL / 2.7 V, then × 10 000 for µm.
- The report plots the output against the voltage, from 0 to 2 Vπ.
- `voltage_v` is the applied voltage: at 0 the light leaves at one output, at Vπ at the other, and at Vπ / 2 it is split evenly. If you change the length, scale `voltage_v` with it.
- `electrodes` names an entry in the design's PDK file, `pdks/<pdk>.json`. Use the ones there.
- **"How fast is it?"** A run does not compute bandwidth. For the stored designs it is in the README table and `docs/eom-designs.md`. For a new one with a layout, ask before installing the extra solvers: `uv sync --group em` once, then `uv run --group em python -m agentpic.frequency_response runs/<run_id>`.

## What cannot be designed yet

Lasers, detectors and complete fibre couplers, among others. `pnpm --silent agentpic capabilities --missing` lists what is missing; anything in neither that list nor the table above is also not supported. Say so plainly and offer the nearest thing that works.

## Changing the code

Read `docs/structure.md` first. Python computes; TypeScript and Zod check everything. The engine never names a device. Use existing open-source solvers. Tests: `pnpm test` and `uv run pytest -q`.
