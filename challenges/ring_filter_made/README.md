# A ring filter, on chips with fabrication errors

One wavelength between 1530 and 1570 nm, with a passband 0.1 nm wide, must leave at `out1`. Its neighbours 3 to 8 nm away on both sides must stay at `out0`. At all five wavelengths at least 85 % must arrive. The chip has errors the program was not told; its heaters may be set once it is made, with at most 300 mW in total and 300 K above the chip.

| Exam | Policy | Passed |
|---|---|---|
| [practice-1](attempts/practice-1.json) | [first version](attempts/policy-1.py) | 6 / 10 |
| [practice-2](attempts/practice-2.json) | [second version](attempts/policy-2.py) | 9 / 10 |
| [final](attempts/final-122a94b.json), tasks from commit `122a94b` | [third version](policy.py), frozen | **9 / 10** |
| [many-1](attempts/many-1.json), 200 new tasks, after the final | the same | 189 / 200 |

**Revisions: 2. Before its heaters were set, no chip worked.** A guide 3 nm too thick already moves a ring's peaks by a whole spacing, so a ring always has to be tuned.

Ten tasks leave much to luck, so all three versions were also tried on the same 200 fresh chips:

| Version | Chips that pass |
|---|---|
| First | 116 / 200 |
| Second | 145 / 200 |
| Third | **180 / 200** |

    uv run --locked python challenges/ring_filter_made/pass_rate.py challenges/ring_filter_made/policy.py 200 7

At 90 to 95 % the third version sits close to the limit: another final exam could also end with 8 of 10. Of the 11 failures in many-1, eight came within 2 % of the 85 % with their heaters set, all with neighbours 4 or 5 nm away. In the other three the peak lay just past its channel; heaters only push it further, almost a whole turn would have been needed, and the judge found nothing better than leaving them off. Three tasks of that exam timed out because the computer was paused, and were sat again.

## What the feedback changed

1. **Couplers.** At 1530 nm they were too weak and at 1570 nm too strong, because a ratio is stated at 1550 nm. The second version sets the share at the wanted wavelength.
2. **Luck.** The second version passed 9 of 10 in practice, but only about 75 % of 100 more chips. A short ring has a wide passband but no room for heaters that shift it by a whole turn; a long ring the reverse. The third version weighs this for each request with closed formulas on 400 imagined chips, off by the errors stated in `challenge.json`. It also stopped insisting that the neighbours lie exactly halfway between two peaks, since close to it is as good.

3. **A fourth version, refused.** In seven of the eight near misses of many-1 the couplers were 3 to 5 % too strong, so a [fourth version](attempts/policy-4.py) gave each wavelength its own share and chose shares in finer steps. In a [comparison](attempts/compare-revision-4.txt) it won five of the tasks it was written for, but passed one fewer of 150 new ones. The rule of that day still said to keep it; the rule was then made stricter, and the third version stays. (That file calls the third version `policy-3.py` and the fourth `policy.py`.)

The third version itself replaced the second with [74 to 84 of 101 tasks](attempts/compare-revision-3.txt), 7 of the 10 won among new ones. What limits it now is the heaters: with enough reach for a whole turn, the same formulas expect more than 99 %. That needs another ring, not other numbers.

In the failed task of the final exam the heaters reached the 300 K limit before the peak arrived at its channel.

## What this does not show

The ring's peaks repeat about every 1.1 nm, so it only separates the wavelengths that were stated: light 1.1 nm away is dropped too. Guides and couplers are loss-free here; in a real ring loss lowers the peak. The errors are assumptions, `sin_demo_v1` belongs to no foundry, and no chip was made.
