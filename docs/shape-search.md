# Planar shape search with local 3D simulation

    uv run --group em python -m agentpic.optimize_shape goals/soi_crossing.json

A goal file describes a planar device as strips whose widths and positions name parameters. The TypeScript core parses it with Zod, resolves every candidate to numbers and rejects those that leave the region, the ranges or the minimum feature. KLayout fills gaps too narrow to make and checks the drawn shape. Only what passes is simulated in 3D by FDTDX, and SciPy's COBYQA proposes the next one. Nothing is sent to a cloud service. See ADR-013 in [architecture.md](architecture.md).

Python computes and TypeScript checks. The finished search goes back to the core (`core/src/shape-result.ts`), which judges every simulated shape again, counts the simulations against the budget, recomputes the loss from the transmitted powers and alone decides whether the goal was met. Scoring lives in `src/agentpic/evaluate_shape.py`, apart from the search; each result carries a fingerprint of the scorer, and a test fails when a stored result was scored by another one.

## Layout and report

    pnpm --silent agentpic shape-layout goals/soi_crossing.json docs/data/soi_crossing.search.json

This takes seconds and writes `design.gds`, `report.html` and `verification.json` to a new folder in `runs/`. Python redraws the winner from its parameters, writes the file, reads it back and measures it. The core (`core/src/shape-layout.ts`) decides whether the file is the simulated shape, keeps the minimum width and spacing, is one piece and brings every port to the edge. The core is on layer 1/0 and the pins on 1/10; these belong to no foundry, so foundry DRC is `not_run`.

## Changing the search itself

    uv run --group em python -m agentpic.compare_strategies round.json

`src/agentpic/strategies.py` holds the search strategies and is the one file meant to be rewritten. Strategies compete with the same number of simulations on `goals/practice`, each from the same four starts: the task's own and three moved by up to 2 % of each range. Only those that win there meet `goals/held-out`. The core decides (`core/src/strategy-verdict.ts`): a strategy is kept only if its mean gain is at least 0.02 dB and 2.5 standard errors, on practice and again on the unseen tasks. A difference within the luck of the start is `undecided`, and an unfair comparison gets no verdict.

**One rewritten strategy has been kept: `one_sided_explorer`, for searches of at most 20 simulations** (round 7 below). Longer searches still use COBYQA, which nothing has beaten there. Rounds 1 to 5 used one start per task and a fixed margin. The verdicts in their tables and text are those given then; judged by today's rules all of those are `undecided`, for the reason measured after round 5. Round 1 ([data](data/strategy-rounds/round-1.json)), 30 simulations per trial, two seeds, loss on a coarse grid that only ranks strategies:

| Practice task | Start | COBYQA | Random points | Spread, then COBYQA |
|---|---|---|---|---|
| Crossing, 6 parameters | 1.135 dB | 0.292 / 0.292 | 1.135 / 1.135 | **0.255 / 0.210** |
| 1×2 splitter, 10 parameters | 2.161 dB | **0.101 / 0.101** | 1.578 / 1.013 | 0.181 / 0.403 |
| Verdict | | in use | rejected | rejected |

Spreading 16 points first helped the crossing but left too few simulations to refine the splitter. Neither newcomer met the unseen tasks.

Round 2 ([data](data/strategy-rounds/round-2.json), [every step](data/strategy-rounds/round-2.journal.jsonl)) tried COBYLA, which needs fewer simulations before its first step. Neither version draws random numbers, so each ran once and counts for both seeds:

| Practice task | COBYQA | COBYLA | COBYLA, first step twice as long |
|---|---|---|---|
| Crossing | 0.292 | 0.332 | **0.248** |
| 1×2 splitter | **0.101** | 0.205 | 0.324 |
| Verdict | in use | rejected | rejected |

COBYLA falls faster at first and then stalls; COBYQA is slow to start and gains most in its last ten steps. Smooth test functions had predicted that COBYLA would win with ten parameters, so they are not a reliable screen for these tasks.

Round 3 ([data](data/strategy-rounds/round-3.json), [every step](data/strategy-rounds/round-3.journal.jsonl)) tried a surface fitted through every score so far, which draws random numbers and so ran twice. It lost: crossing 0.345 / 0.319 against 0.292, splitter 0.247 / 0.240 against 0.101.

The next strategy, `one_sided_descent`, is not a textbook method. It was written from these journals: a probe in one direction already tells what the other would, loss cannot fall below zero, and the best steps were short.

Round 4 ([data](data/strategy-rounds/round-4.json), [every step](data/strategy-rounds/round-4.journal.jsonl)) rejected it: crossing 0.320 / 0.294 against 0.292, splitter 0.239 / 0.241 against 0.101. Its journal shows why. After 15 simulations it was ahead, 0.40 against 0.41 on the crossing and 0.35 against 1.46 on the splitter. Then its steps shrank to about a tenth of COBYQA's and it hardly moved. The rule about short steps looked wrong, so `one_sided_strides` dropped it and kept the other two.

Round 5 ([data](data/strategy-rounds/round-5.json), [every step](data/strategy-rounds/round-5.journal.jsonl)) rejected that too: crossing 0.363 / 0.314, splitter 0.288 / 0.188. Longer steps did not help, so step length was not the reason, or not the only one. The early lead is real in both rounds; what stops the descent is not yet known. The two runs on the splitter differ by 0.10 dB through chance alone, while COBYQA, which draws no random numbers, ran once.

**How much of the baseline's score is luck?** ([data](data/strategy-rounds/baseline-spread.json)) COBYQA draws no random numbers, so it had run once per task. Started from points moved by at most 0.02 in each normalized dimension, it reaches:

| 30 simulations | The one run used in the rounds | Three moved starts | Mean of the four |
|---|---|---|---|
| Crossing | 0.292 dB | 0.351, 0.274, 0.345 dB | 0.315 dB |
| Splitter | 0.101 dB | 0.096, 0.314, 0.132 dB | 0.161 dB |

On the splitter it varies by 0.22 dB, ten times the 0.02 dB margin of the verdict, and the run used in the rounds was one of its better ones. The close rejections are therefore not evidence that COBYQA is better: on the crossing, the round 4 rule (0.320 / 0.294) is level with it. On the splitter the rules' runs, 0.19 to 0.24 dB in the better cases, lie inside its spread but above its mean. The judge now asks for several starts and compares the gain with its spread.

**Why the descent stood still.** The journals show that on the splitter its later steps had covered about 3 of the 10 directions; the surface it fits knows nothing about the others, however long or short the steps are. COBYQA keeps all of them covered. `one_sided_explorer` therefore follows every failed step with a look in the direction its nearest scores say least about. Round 6 compares it with the descent and COBYQA.

Round 6 ([data](data/strategy-rounds/round-6.json), [every step](data/strategy-rounds/round-6.journal.jsonl)) could not separate them at 30 simulations. Means over the same four starts:

| | COBYQA | `one_sided_descent` | `one_sided_explorer` |
|---|---|---|---|
| Crossing | 0.302 dB | 0.271 dB | 0.286 dB |
| Splitter | 0.157 dB | 0.258 dB | 0.172 dB |
| Mean gain over COBYQA | | −0.035 ± 0.025 dB | +0.001 ± 0.013 dB |
| Verdict | in use | undecided | undecided |

On the splitter the explorer beat the descent from all four starts, which supports the diagnosis above. It ends level with COBYQA, not ahead of it.

It gets there sooner, though. Cut off after 20 shapes, the same searches stand at 0.386 dB (COBYQA) against 0.332 dB (explorer) on the crossing and 0.736 against 0.265 dB on the splitter, and the explorer leads from all eight starts. By 25 the lead has mostly gone. **This was noticed after the fact, so it is an idea and not a result.** Round 7 tests it with everything fixed beforehand: 20 simulations, `one_sided_explorer` against COBYQA, four starts nobody has used (seeds 4 to 7), the same judge, and the unseen tasks if it wins. A win would mean a better search when simulations are scarce, nothing more.

    uv run --group em python -m agentpic.compare_strategies round-7.json --only one_sided_explorer --simulations 20 --seeds 4 5 6 7

Round 7 ([data](data/strategy-rounds/round-7.json), [every practice step](data/strategy-rounds/round-7.journal.jsonl)) kept it. Means over the four new starts, 20 simulations:

| Task | COBYQA | `one_sided_explorer` | Explorer better / worse / equal |
|---|---|---|---|
| Practice: crossing, 6 parameters | 0.374 dB | 0.334 dB | 4 / 0 / 0 |
| Practice: splitter, 10 parameters | 0.857 dB | 0.639 dB | 3 / 0 / 1 |
| Unseen: silicon nitride crossing | 0.090 dB | 0.093 dB | 2 / 2 / 0 |
| Unseen: O-band splitter | 0.398 dB | 0.146 dB | 4 / 0 / 0 |

The mean gain is 0.129 ± 0.046 dB on practice and 0.124 ± 0.033 dB on the unseen tasks. Most of it comes from the splitters; on the unseen crossing the two are level. Two shapes of device on a coarse grid are little to generalize from. The steps on the unseen tasks are left out of the data, so that the next strategy cannot be written from them.

## Check against published designs

Two devices published in [autophotonicdesign](https://github.com/flexcompute/autophotonicdesign), drawn from their source code and simulated on an Apple M4. Silicon 3.47 in oxide 1.44, 500 × 220 nm guides. The authors' figures come from Tidy3D.

| Published device | Reported by its authors | FDTDX, 55 nm grid | 36.7 nm | 27.5 nm |
|---|---|---|---|---|
| Crossing, 6 × 6 µm, mean of 11 wavelengths, 1500–1600 nm | 0.111 dB | 0.127 dB | 0.113 dB | **0.112 dB** |
| 1×2 splitter, 10 × 4 µm, 1550 nm | 0.015 dB | 0.059 dB | 0.000 dB | **−0.007 dB** |

The crossing agrees within 0.005 dB (0.116 dB on a 22 nm grid). The splitter comes out with slightly more light than was launched, which is impossible: its reference guide also carries a little light from the plane source that is not in the mode. That bounds the accuracy at about 0.02 dB, so the splitter is lossless within the error and no search can show an improvement on it here.

## A finished 1×2 splitter

[`goals/soi_1x2_broadband.json`](../goals/soi_1x2_broadband.json) asks for at most 0.1 dB, averaged over 1500–1600 nm. The [result](data/soi_1x2_broadband.search.json) meets it on a 27.5 nm grid:

| Wavelength | 1500 nm | 1525 nm | 1550 nm | 1575 nm | 1600 nm | Mean |
|---|---|---|---|---|---|---|
| Loss | 0.07 dB | 0.11 dB | 0.02 dB | 0.05 dB | 0.14 dB | **0.081 dB** |

Its shape came in two steps. In the strategy rounds COBYQA took a poor 2.16 dB shape to 0.10 dB on the coarse grid; from there 20 more simulations went from 0.099 to 0.081 dB on the fine one. That last gain is no larger than the error of about 0.02 dB. The two outputs of this symmetric shape differ by up to 1.3 % of the light, which is also numerical error. Fabrication tolerance has not been simulated.

    pnpm --silent agentpic shape-layout goals/soi_1x2_broadband.json docs/data/soi_1x2_broadband.search.json

## First search: the crossing

The goal file asks for a crossing below 0.1 dB from six widths of its arms. Two searches of 50 simulated shapes each, from the published shape and from a narrow centre, stopped at nearly the same loss. The second one's journal and outline are in [data/soi_crossing.search.json](data/soi_crossing.search.json).

| Solver | Grid | First search | Second search | Published design |
|---|---|---|---|---|
| FDTDX | 27.5 nm | 0.108 dB | 0.106 dB | 0.112 dB |
| FDTDX | 22 nm | 0.109 dB | 0.106 dB | 0.116 dB |
| Meep 1.36 (run by hand) | 36.7 nm | 0.128 dB | 0.126 dB | 0.125 dB |
| Meep 1.36 (run by hand) | 27.5 nm | 0.122 dB | 0.120 dB | 0.119 dB |

**Result: level, and the goal was not met.** FDTDX puts the search results up to 0.01 dB ahead, Meep 0.001 to 0.003 dB behind. The solvers differ by more than the designs do.

Two errors were found on the way:

- **A shape that cannot be made.** An earlier search reported 0.073 dB. Its arms flared where they cross and left slivers far below 150 nm. KLayout now fills every gap below the minimum feature, checks width and spacing, and the filled shape is the one simulated. Filling also rounds inner corners, which costs the published shape about 0.01 dB; the table shows it as published, without that.
- **A mirror plane.** The first version of this page gave 0.119 and 0.129 dB for FDTDX. Those runs used a mirror plane at y = 0 to halve the work. FDTDX puts a conducting wall there, where the field is largest; on a 55 nm grid it raised a splitter's loss from 0.19 to 0.92 dB. The adapter no longer uses it.

## Limits

- Outputs must leave to the east, so no bends yet.
- Losses below about 0.02 dB cannot be resolved.
- The search is local and has no gradients. Goal files describe a core with vertical walls and no slab. The FDTDX adapter also accepts a slab and sloped walls, but searches do not use them yet.
- Results do not enter a PDK or a circuit yet, and nothing has been fabricated.
