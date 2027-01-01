# A modulator, on chips with fabrication errors

The request states the highest switching voltage, the lowest bandwidth between 50 Ω ends and the highest loss. The program answers with a lithium tantalate modulator. The judge then makes a virtual chip that is off by amounts the program was not told, and measures it **as made**: there is nothing to set afterwards, so every exam counts zero-shot.

| Exam | Policy | Passed |
|---|---|---|
| [practice-1](attempts/practice-1-easier-rules.json), rules still easier | [first version](attempts/policy-1.py): the recipe from AGENTS.md | 10 / 10 |
| [practice-2](attempts/practice-2.json) | the same | 10 / 10 |
| [final 1](attempts/final-4a03b3f.json), tasks from commit `4a03b3f` | the same, frozen | **6 / 10, failed** |
| [practice-3](attempts/practice-3.json) | [second version](policy.py) | 10 / 10 |
| [final 2](attempts/final-6962c15.json), tasks from commit `6962c15` | the same, frozen | **9 / 10** |
| [many-1](attempts/many-1.json), 200 new tasks, after the final | the same | 200 / 200 |

**First version: 6 of 10 in its final exam. Revisions: 1.**

After practice-1 the bandwidth asked for was raised from 45–62 % to 62–72 % of what an error-free design reaches, because the chips passed with far too much to spare. That was before any final exam.

## What the feedback changed

All four failures of the first final exam needed 0.01 to 0.04 V too much, while their bandwidth had 8 to 28 % to spare. The recipe added 12 % for an efficiency that may be 12 % low, but 1 / 0.88 is 1.136. The second version covers the worst efficiency exactly and gives the rest to bandwidth. Two practice exams had not shown this: only efficiencies below 0.893 do, about one chip in ten.

The one failure of the second final exam is of another kind: below 2.83 V it reached 33.8 of 34.9 GHz. A shorter line would need too much voltage, so no length of these electrodes makes that chip pass.

**The 200 new tasks do not remove this weak spot.** They all passed, but only 3 of them asked for less than 2.9 V, where the failed task lies, and the closest one, below 2.85 V, reached 34.22 of 34.2 GHz. Expect failures where a very low voltage, a high bandwidth and a high resistance come together.

**Would other electrodes help? Not enough.** A search for the lowest voltage at 40 GHz (52 cross-sections, [goal](../../goals/ltoi_low_voltage.json), [result](../../docs/data/ltoi_low_voltage.search.json)) chose a 20.5 µm signal line. It reflects less, but on the failed task, with that chip's resistance and the length that covers the worst efficiency, it is slower:

| Signal / gap | Bandwidth, 34.9 GHz asked |
|---|---|
| 15 / 5.85 µm, in use | 34.1 GHz |
| 20.5 / 5.85 µm, found by the search | 32.4 GHz |
| 12 / 5.85 µm | 34.6 GHz |
| 22 / 5.75 µm | 32.0 GHz |

The search had also been told to keep reflections below −15 dB, which the exam does not ask. The policy therefore keeps its electrodes, and the task counts as failed. These figures come from a coarser mesh than the exam's.

## The errors

| What is off | Range | Basis |
|---|---|---|
| Electro-optic efficiency | 0.88 to 1 of the PDK's value | The coefficient [measured at 1558 nm](../../docs/eom-designs.md) is 12 % lower |
| Resistance of the metal | 1 to 1.3 times that of gold | Assumed |

The bandwidth is computed again for every length and chip from cross-sections solved with finite elements, with pads and tapers. One layout from the first final exam was also run through the foundry's DRC: 46 rules, no violation.

## What this does not show

The couplers and the light's loss have no errors here, the metal's thickness is an assumption, and the coefficient at the end of the range is a measurement by others, not of this foundry's film. No chip was made.
