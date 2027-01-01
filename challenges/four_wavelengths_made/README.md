# Four wavelengths, on chips with fabrication errors

Four evenly spaced wavelengths, 5 to 15 nm apart within 1510 to 1590 nm, enter one guide. Each must leave at its own output, in order. The design is then "made" as a virtual chip whose errors nobody told the program. A chip passes when, with its heaters set, at least 90 % of each wavelength arrives, with at most 450 mW of heat and heaters at most 300 K hotter than the chip.

| Exam | Policy | As made | After setting the heaters |
|---|---|---|---|
| [practice-1](attempts/practice-1.json) | [first version](attempts/policy-1.py) | 1 / 10 | **6 / 10** |
| [practice-2](attempts/practice-2.json), 60 chips | [second version](attempts/policy-2.py) | 0 / 60 | **0 / 60**, every design refused |
| [practice-3](attempts/practice-3.json), 60 new chips | [third version](policy.py) | 2 / 60 | 60 / 60 |
| [final](attempts/final-0129c4f.json), chips drawn from commit `0129c4f` | the same, frozen | 1 / 10 | **10 / 10** |

**First version: 6 of 10, in practice. Revisions: 2.** Practice-1 is a repeat of the same tasks with the first version: the policy had been edited while the first sitting was still running, so that record was void. Both gave the same results. The exam now refuses to report when the policy changes under it.

## The design

Three interferometers. The first separates the first and third wavelength from the second and fourth; the other two separate each pair. The rules come from the [two-wavelength program](../two_wavelengths_made/README.md): couplers that are even at the wavelengths of the crossed output, and a heater on each arm, because a heater only ever adds phase.

## What the feedback changed

The light was right from the start: once set, each of the first ten chips sent at least 98 % of every wavelength to its output. The failures were in the check of the spectrum. The closer the channels, the narrower the peaks, and a point every half nanometre was too coarse for channels 5 and 8 nm apart. The second version tied the step to the spacing, but gave an even number of points, which the core refuses. The third gives an odd number, and was tried on the closest and the widest spacing before its exam.

## What this does not show

- **It does not work before its heaters are set.** Six arms must all be right to a fraction of a wavelength.
- Only the four wavelengths themselves are judged. The channels are narrow and rounded; a real system also needs a passband.
- The errors are the [same assumptions](../two_wavelengths_made/README.md#the-errors) as for two wavelengths, and one solver found their effect. Losses, reflections and crosstalk between heaters are left out, and the judge sets the heaters with perfect knowledge of the light at every output.
- No chip was made.
