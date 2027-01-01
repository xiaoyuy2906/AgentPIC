# A splitter for any ratio, on chips with fabrication errors

A stated share of the light, 10 to 90 %, must leave at `out1` and the rest at `out0`. It may be off by at most 3 % of all light, at a middle wavelength between 1530 and 1570 nm and 10 to 25 nm to either side. The chip has errors the program was not told; its heaters may be set once it is made, with at most 150 mW in total and 300 K above the chip.

| Exam | Policy | As made | After setting the heaters |
|---|---|---|---|
| [practice-1](attempts/practice-1.json) | [first version](attempts/policy-1.py): one coupler, the recipe AGENTS.md gave | 4 / 10 | **4 / 10** |
| [practice-2](attempts/practice-2.json), 60 new chips | [second version](policy.py) | 8 / 60 | 60 / 60 |
| [**final-dce7331**](attempts/final-dce7331.json), tasks fixed by the commit | second version, frozen | **0 / 10** | **10 / 10** |

**First version: 4 of 10, in practice. Revisions: 1.** On [the same 70 tasks](attempts/compare-revision-2.txt) the second version passed 70 and the first 15.

## What the feedback changed

One coupler sends about 2 % more light across for every 10 nm of wavelength, a made coupler is a few per cent too strong or too weak, and nothing on the chip can correct either. All six failures were of this kind.

The second version is a short interferometer between two even couplers. Its share is set by a length difference of less than half a wavelength between the arms, and that hardly changes with wavelength. Each arm has a heater, as the [lessons](../LESSONS.md) say. The arms are 464 µm long instead of 800, because a guide collects phase error along its whole length.

**The price:** without setting its heaters the second version works less often, 8 of 60, than the single coupler, 4 of 10. Half of its chips are off by more than 12 % as made. For a splitter that nobody will adjust, over a narrow band, one coupler can be the better choice.

## What this does not show

The errors are the [same assumptions](../two_wavelengths_made/README.md#the-errors) as for two wavelengths, and one solver found their effect. Losses, reflections and crosstalk between heaters are left out, and the judge sets the heaters with perfect knowledge of the light. No chip was made.
