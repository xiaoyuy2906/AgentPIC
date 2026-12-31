# Two wavelengths

Light of two wavelengths enters one guide; the program must send each to its own output. Wavelengths lie within 1510–1590 nm, 10 to 40 nm apart, in either order. A task passes when at least 98 % of each arrives, the heaters take at most 20 mW and every check of the design flow passes.

| Exam | Policy | Passed |
|---|---|---|
| [practice-1](attempts/practice-1.json) | [first version](attempts/policy-1.py): the recipe then in AGENTS.md | **0 / 10** |
| [practice-2](attempts/practice-2.json), new tasks | [second version](policy.py) | 10 / 10 |
| [final](attempts/final-89509e9.json), tasks drawn from commit `89509e9` | the same, frozen | **10 / 10** |

**First version: 0 of 10. Revisions: 1.**

## What the feedback changed

- **Heaters took 120 to 241 mW.** The first version set the extra length from the channel spacing alone and left the phase to the heater. In the failures one rule held: the first output is bright when the arms differ by half a turn, the second at whole turns. The program now picks the length that gives those phases, and the heater rests.
- **1510 nm arrived with 96.6 % although its phase was right.** The couplers split evenly only at 1550 nm. The output that needs even couplers is the second one; at the first, two equal couplers cancel whatever their ratio. The program now draws the couplers for the second wavelength.

## With a second solver

The designs rest on guide data from FDTDX, which steps fields through time. meow, a mode solver, gives an effective index lower by 0.0003, a group index lower by 0.0006 and a coupling lower by 0.4 % for the same drawn guide. With its numbers the ten designs of the final exam, unchanged and with their heaters off, pass again: **10 / 10**, with at least 99.8 % of each wavelength at its output.

    uv run --locked python scripts/second_solver.py challenges/two_wavelengths/attempts/final-89509e9.json

Both solvers use the same material data, and the bends of the couplers still come from FDTDX alone.

## What this does not show

The policy and the judge use the same compact model of the guides and couplers, without fabrication errors, so a formula that inverts the model can be nearly perfect. It proves the rules and the code, not a chip. On [virtual chips with fabrication errors](../two_wavelengths_made/README.md) the same program passed only 5 of 10.
