# Lessons

Read this before writing or revising a policy. Each line cost a failed exam; the last column says what now catches it. Add a line when a failure teaches something that another device could repeat.

| Lesson | Learned from | Caught by |
|---|---|---|
| A heater only adds phase. Put one on each arm, or errors of one sign cannot be repaired. | Two wavelengths made, practice-1: 5 of 10 | `compare` |
| What must hold over a band or on a made chip should depend on a phase that heaters can set, not on one coupler. But without adjustment the simpler part survives more often. | Splitter, practice-1: 4 of 10 | `compare` |
| State a coupler's ratio for the wavelength where it matters, not for 1550 nm. The ring repeated this mistake of the first multiplexer. | Ring filter, practice-1: 6 of 10 | `compare` |
| Cover the worst chip exactly: an efficiency 12 % low needs 1 / 0.88 of the length, not 1.12. | Modulator, first final: 6 of 10 | `compare` |
| The closer the channels, the narrower the peaks: tie the wavelength step to the spacing, and keep the number of points odd. | Four wavelengths, practice-1 and -2: 6 of 10, 0 of 60 | `tests/test_virtual_chip.py` designs the closest and the widest spacing; the core refuses an even number |
| Run one design before a long exam. | Four wavelengths, practice-2: all 60 refused for one reason | nothing but this line |
| Ten tasks are too few to choose between versions: 9 of 10 was really about 75 %. | Ring filter, practice-2 | `compare` needs earlier and new tasks |
| Passing the tasks a revision was written for proves nothing. The ring's fourth version won five of them and was one worse on 150 new tasks. | Ring filter, revision 4 | `compare` refuses a loss on new tasks |
| Do not edit a policy while it is examined. | Four wavelengths, practice-1 | `exam` voids the result; `compare` uses copies |
| A search for a better part may answer another question: the electrodes found for low reflection were slower. Check them on the failed task itself. | Modulator, after the second final | nothing but this line |
