# Planar shape search with local 3D simulation

    uv run --group em python -m agentpic.optimize_shape goals/soi_crossing.json

A goal file describes a planar device as strips whose widths and positions name parameters. The TypeScript core parses it with Zod, resolves every candidate to numbers and rejects those that leave the region, the ranges or the minimum feature. Only the rest are simulated in 3D by FDTDX, and SciPy's Nelder-Mead proposes the next one. Nothing is sent to a cloud service. See ADR-013 in [architecture.md](architecture.md).

## First example: a silicon crossing

`goals/soi_crossing.json` uses the setting of the crossing published in [autophotonicdesign](https://github.com/flexcompute/autophotonicdesign): silicon 3.47 in oxide 1.44, 500 × 220 nm guides, a 6 × 6 µm region, 150 nm minimum feature, and the mean transmission at 11 wavelengths from 1500 to 1600 nm. The search starts from four widths that approximate their design, so it explores its neighbourhood, not new kinds of shape. It simulated 40 shapes in about half an hour on an Apple M4 and stopped at its budget; the journal is in [data/soi_crossing.search.json](data/soi_crossing.search.json).

Both devices, solved again with the same solver and grid:

| Solver | Grid | Search result | Published design |
|---|---|---|---|
| FDTDX | 27.5 nm | 0.119 dB | 0.130 dB |
| FDTDX | 22 nm | 0.119 dB | 0.129 dB |
| Meep 1.36 (run by hand) | 36.7 nm | 0.136 dB | 0.125 dB |

The authors report 0.111 dB for their design with Tidy3D.

**Result: inconclusive.** FDTDX puts the search result about 0.01 dB ahead; Meep, on a coarser grid, puts it 0.01 dB behind. The two solvers differ by as much as the designs do, so this is not an improvement on the published crossing. The goal of 0.11 dB was not met either.

## Limits

- Only an output in line with the input and of the same width can be scored, so no splitters or bends yet.
- The search is local and has no gradients.
- Results do not enter a PDK, a circuit or a layout, and nothing has been fabricated.
