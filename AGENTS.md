# Instructions for AI agents

People describe a photonic device in plain words, in any language. You write the JSON, run it and explain the result. **Never ask a person to write or edit JSON.**

## From a request to a design

1. Pick the nearest starting file from the table below and read it.
2. Write your version to `my-designs/<name>.json`, with a new `name`. Do not edit `designs/`; those files are generated.
3. Run `pnpm --silent agentpic design my-designs/<name>.json`. It checks, simulates, draws and verifies, usually in one or two minutes with nothing shown until the end, and prints a summary.
4. If it is refused or a check fails, read the reason, change the design and run again. Never weaken a check or edit `core/`, `src/` or `pdks/` to make a design pass.
5. Reply in the person's language and plain words: what you designed, the key numbers, and the path of `report.html`. Report only numbers from the run's files, from a command named here, or from this repository's docs (then say that they belong to a stored design), and pass on every line marked NOTE.

**Changing a design:** every run is kept. `pnpm --silent agentpic history <name>` lists its versions, `diff <run_id> <run_id>` shows what changed in the design and in the results, and `restore <run_id> my-designs/<new name>.json` brings an earlier one back without overwriting anything. After a change, tell the person what got better and what got worse. To let them follow along in a browser, start `pnpm --silent agentpic serve` in the background and give them the address it prints.

Always say that the results are simulated, not measured. If something was not computed, say so.

## Components and where to start

| Request | Start from |
|---|---|
| Electro-optic modulator or voltage switch | `designs/mzm_ltoi_100g.json` (lithium tantalate), `designs/mzm.json` (lithium niobate), `designs/mzm_low_voltage.json` (lithium niobate, below 2 V) |
| Interferometer or wavelength filter | `designs/mzi.json`; with a target `designs/mzi_target.json` |
| Tunable interferometer | `designs/mzi_tunable.json` (you set the phase; the run gives the heater power for it, see heaters below) |
| Separate or combine two or four wavelengths (WDM) | the programs under two wavelengths below; `designs/wdm_2ch.json` is a finished example for 1540 and 1560 nm |
| Several filter stages | `designs/mzi_cascade.json`, `designs/mzi_cascade_target.json` |
| Ring resonator or add-drop filter | `designs/ring.json`; resonance at a wavelength `designs/ring_target.json`, which works only while its tuning section is held at the printed phase. Say so. See rings below. |
| Split light in a chosen ratio | `designs/power_split.json`: `coupling_ratio` is the share that leaves at `out1`, the rest leaves at `out0`. The ratio drifts with wavelength. If it must hold over a band, or the chip may be adjusted, use the program under splitters below; for an even split over 1500–1600 nm, the 1×2 splitter |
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
- **Drop one wavelength, 1530 to 1570 nm, and let neighbours 3 to 8 nm away pass:** a program that has passed an exam writes the design. List the channel, its two edges 0.05 nm away, then both neighbours:

      echo '{"input_port": "in0", "channels": [{"wavelength_nm": 1550, "output_port": "out1"}, {"wavelength_nm": 1549.95, "output_port": "out1"}, {"wavelength_nm": 1550.05, "output_port": "out1"}, {"wavelength_nm": 1545, "output_port": "out0"}, {"wavelength_nm": 1555, "output_port": "out0"}]}' | uv run --locked python challenges/ring_filter_made/policy.py > my-designs/ring.json

  Set its `name` and run it. Pass on that a made chip works only after its two heaters are set (then about 90 % of virtual chips do), that its peaks repeat about every 1.1 nm, and that losses are left out.
- If `spectral_sampling` fails, the peaks are too narrow for the wavelength steps: raise `sweep_points` or lower `sweep_span_nm`.

## Two wavelengths

For any two wavelengths within 1510–1590 nm and 10–40 nm apart, a small program writes the design; the first wavelength leaves at `out0`, the second at `out1`:

    echo '{"input_port": "in0", "channels": [{"wavelength_nm": 1540, "output_port": "out0"}, {"wavelength_nm": 1560, "output_port": "out1"}]}' | uv run --locked python challenges/two_wavelengths_made/policy.py > my-designs/two.json

Set its `name`, run it as usual and read the power at both wavelengths in the report. Outside that range it has not been examined. Pass on that a made chip needs its two heaters set (as made, only 2 of 10 virtual chips with fabrication errors worked; after setting, all 10), and that the channels are narrow: for channels 20 nm apart, about 15 % of the light takes the wrong output 5 nm away from a channel's centre.

**Four evenly spaced wavelengths**, 5 to 15 nm apart within 1510–1590 nm, one output each:

    echo '{"input_port": "in0", "channels": [{"wavelength_nm": 1535, "output_port": "out0"}, {"wavelength_nm": 1545, "output_port": "out1"}, {"wavelength_nm": 1555, "output_port": "out2"}, {"wavelength_nm": 1565, "output_port": "out3"}]}' | uv run --locked python challenges/four_wavelengths_made/policy.py > my-designs/four.json

The same warnings hold, more strongly: as made, hardly any virtual chip worked; after setting its six heaters, all did.

## Splitters

**A share of 10 to 90 % that holds over a band**, 20 to 50 nm wide around 1530–1570 nm. List the same share at the middle and both ends:

    echo '{"input_port": "in0", "channels": [{"wavelength_nm": 1530, "output_port": "out1", "power": 0.3}, {"wavelength_nm": 1550, "output_port": "out1", "power": 0.3}, {"wavelength_nm": 1570, "output_port": "out1", "power": 0.3}]}' | uv run --locked python challenges/splitter_made/policy.py > my-designs/splitter.json

Set its `name` and run it. Pass on that a made chip needs its two heaters set: as made, only 8 of 60 virtual chips kept the share within 3 %; after setting, all did. If nobody can adjust the chip, one coupler (`designs/power_split.json`) works more often, though still in fewer than half the cases.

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

  Aim lower than asked, because a made device is expected to need more: divide by 1.14 for lithium tantalate, by 1.2 for lithium niobate (`docs/eom-designs.md`).
- **Lithium tantalate below a voltage, 2.8 to 6.2 V:** a program that has passed an exam writes the design, with that reserve:

      echo '{"maximum_half_wave_voltage_v": 3}' | uv run --locked python challenges/modulator_made/policy.py > my-designs/modulator.json

  Set its `name` and run it. It gives the shortest line that meets the voltage, so also the fastest with these electrodes; it does not check a bandwidth that was asked for.
- The report plots the output against the voltage, from 0 to 2 Vπ.
- `voltage_v` is the applied voltage: at 0 the light leaves at one output, at Vπ at the other, and at Vπ / 2 it is split evenly. If you change the length, scale `voltage_v` with it.
- `electrodes` names an entry in the design's PDK file, `pdks/<pdk>.json`. Use the ones there.
- **"How fast is it?"** A run does not compute bandwidth. For the stored designs it is in the README table and `docs/eom-designs.md`. For a new one with a layout, ask before installing the extra solvers: `uv sync --group em` once, then `uv run --group em python -m agentpic.frequency_response runs/<run_id>`.

## What cannot be designed yet

Lasers, detectors and complete fibre couplers, among others. `pnpm --silent agentpic capabilities --missing` lists what is missing; anything in neither that list nor the table above is also not supported. Say so plainly and offer the nearest thing that works.

## Changing the code

Read `docs/structure.md` first, and `challenges/LESSONS.md` before writing or revising a program in `challenges/`; `pnpm -s compare` decides whether a revision stays. Python computes; TypeScript and Zod check everything. The engine never names a device. Use existing open-source solvers. Tests: `pnpm test` and `uv run pytest -q`.
