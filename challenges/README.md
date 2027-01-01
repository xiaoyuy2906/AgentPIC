# Design policies without neural networks

A **policy** here is a short program that turns a request into a chip design at once: no search, no neural network, nothing learned that a person cannot read. An AI agent writes it, sits a practice exam, reads what failed and changes the code. This is heuristic learning, and the rules below follow the [challenge Jiayi Weng (@Trinkle23897)](https://x.com/Trinkle23897) set for robots.

## Rules

1. **No neural network in the policy**, also not hidden in a library or as copied weights. Formulas, classical optimizers and rules of thumb are all fine. Everything that decides the design counts as policy. The programs do use fitted numbers: the process files give the index and coupling of each guide, solved from its cross-section, and how they shift with each error.
2. **The goal comes first.** `challenge.json` fixes the ranges, the limits and the pass rate (at least 90 % of at least 10 tasks) before the policy is written.
3. **The judge is separate.** The TypeScript core draws the tasks, runs the whole design flow and reads the simulated spectrum. What a policy claims about its own design counts for nothing.
4. **Practice is free, the final is not.** Any seed may be used for practice. The final exam runs on a clean commit and draws its tasks from that commit's hash, so nobody can pick easy ones. An exam file is never overwritten.
5. **Failures stay.** Every exam and every earlier version of the policy is kept in `attempts/`, with the commit, the seed and the result of each task.
6. **Two numbers are reported:** how many tasks the first version passed, and how many times the policy was changed.
   With fabrication errors a third is added: how many chips work as made, before anyone sets their heaters.
7. **A revision must earn its place.** `compare` lets the old and the new version design the same tasks for the same chips: those of earlier exams, with every one that failed, and at least ten new ones. The new version is refused when it passes fewer of the earlier tasks, fewer of the new ones, or no more in all without being shorter. So a program may also improve by losing code.
8. **Lessons are shared.** What one device taught is written in [LESSONS.md](LESSONS.md) and read before the next program is written.
9. **Say what is real.** All of this is simulation. The counterpart of a real robot is a fabricated, measured chip, and there is none yet.

## Challenges so far

| Challenge | First version | Revisions | Final exam |
|---|---|---|---|
| [Two wavelengths](two_wavelengths/README.md), ideal chips | 0 / 10 | 1 | 10 / 10 |
| [Two wavelengths](two_wavelengths_made/README.md), chips with fabrication errors | 5 / 10 | 1 | 10 / 10 |
| [Modulator](modulator_made/README.md), chips with fabrication errors | 6 / 10 | 1 | 9 / 10 |
| [Ring filter](ring_filter_made/README.md), chips with fabrication errors | 6 / 10, in practice | 2 | 9 / 10 |
| [Four wavelengths](four_wavelengths_made/README.md), chips with fabrication errors | 6 / 10, in practice | 2 | 10 / 10 |
| [Splitter for any ratio](splitter_made/README.md), chips with fabrication errors | 4 / 10, in practice | 1 | 10 / 10 |

Ten tasks say little, so each frozen program with fabrication errors then sat 200 more: two wavelengths 200, modulator 200, ring filter 189. The modulator's 200 held few of the hardest requests; its page says where it still fails.

## Sit an exam

    pnpm -s exam challenges/two_wavelengths my-seed

It takes about two minutes. After changing a program, compare the two versions:

    pnpm -s compare challenges/ring_filter_made attempts/policy-2.py policy.py my-other-seed

To try your own policy, copy the folder, rewrite `policy.py` (a task arrives as JSON on standard input, a design leaves on standard output) and open a pull request with its `attempts/`. New tasks, shorter programs and better rules are all welcome; name what you build on.
