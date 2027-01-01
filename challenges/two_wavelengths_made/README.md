# Two wavelengths, on chips with fabrication errors

The task of [two_wavelengths](../two_wavelengths/README.md), but every design is then "made" as a virtual chip whose errors nobody told the program. The judge measures it as made, sets its heaters and measures it again. A chip passes when at least 95 % of each wavelength arrives, with at most 150 mW of heat and heaters at most 300 K hotter than the chip.

| Exam | Policy | As made | After setting the heaters |
|---|---|---|---|
| [practice-1](attempts/practice-1.json) | [first version](attempts/policy-1.py): the frozen program that passed 10 / 10 on ideal chips | **3 / 10** | **5 / 10** |
| [practice-2](attempts/practice-2.json), new chips | [second version](policy.py) | 4 / 10 | 10 / 10 |
| [final](attempts/final-d784a49.json), chips drawn from commit `d784a49` | the same, frozen | 2 / 10 | **10 / 10** |
| [many-1](attempts/many-1.json), 200 new chips, after the final | the same | 73 / 200 | 200 / 200 |

**First version: 5 of 10. Revisions: 1.** An earlier run of practice-1 crashed in the judge before measuring any chip; it was repeated after the repair and is not listed.

## What the feedback changed

Of the five failures, four left their heater off and one ran into the power limit. A heater only ever adds phase, so one heater can repair errors of one sign. The second version puts a heater on each arm. No chip in the final exam needed more than 84 mW, and none of the 200 more than 129 mW.

What it did not change: hardly any chip works as made. The channels sit 10 to 40 nm apart, and a phase error of a tenth of a turn already sends about 10 % of the light the wrong way. **Without setting the heaters, this device should not be expected to work.**

## The errors

| What is off | Standard deviation | Where |
|---|---|---|
| Guide width | 10 nm | the whole chip |
| Core thickness | 4 nm | the whole chip |
| Core index | 0.005 | the whole chip |
| Guide width | 1 nm | each arm on its own |

These are assumptions, fixed before the first exam. For comparison, a [published wafer study](https://doaj.org/article/1a997bff4e9e4076a3aecea04b700439) found 2.6 nm in width and 1.1 nm in thickness across one wafer. How much each error changes the guide and the coupler was solved with meow (`scripts/process_sensitivity.py`).

## What this does not show

- A virtual chip is a model. No chip was made, so there is no real zero-shot rate yet.
- The errors change the same compact models the design uses. A second solver agrees on the [error-free guide](../two_wavelengths/README.md#with-a-second-solver), but only one has solved what the errors do.
- The judge sets the heaters with perfect knowledge of the light at both outputs. Crosstalk between heaters, reflections and loss are left out.
