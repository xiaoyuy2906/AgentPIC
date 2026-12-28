# Planar shape search with local 3D simulation

    uv run --group em python -m agentpic.optimize_shape goals/soi_crossing.json

A goal file describes a planar device as strips whose widths and positions name parameters. The TypeScript core parses it with Zod, resolves every candidate to numbers and rejects those that leave the region, the ranges or the minimum feature. Only the rest are simulated in 3D by FDTDX, and SciPy's COBYQA proposes the next one. Nothing is sent to a cloud service. See ADR-013 in [architecture.md](architecture.md).

## Check against published designs

Two devices published in [autophotonicdesign](https://github.com/flexcompute/autophotonicdesign), drawn from their source code and simulated on an Apple M4. Silicon 3.47 in oxide 1.44, 500 × 220 nm guides. The authors' figures come from Tidy3D.

| Published device | Reported by its authors | FDTDX, 55 nm grid | 36.7 nm | 27.5 nm |
|---|---|---|---|---|
| Crossing, 6 × 6 µm, mean of 11 wavelengths, 1500–1600 nm | 0.111 dB | 0.127 dB | 0.113 dB | **0.112 dB** |
| 1×2 splitter, 10 × 4 µm, 1550 nm | 0.015 dB | 0.059 dB | 0.000 dB | **−0.007 dB** |

The crossing agrees within 0.001 dB. The splitter comes out with slightly more light than was launched, which is impossible: its reference guide also carries a little light from the plane source that is not in the mode. That bounds the accuracy at about 0.02 dB, so the splitter is lossless within the error and no search can show an improvement on it here.

## First search: the crossing

`goals/soi_crossing.json` starts from four widths that approximate the published crossing, so it explores its neighbourhood. The journal of 40 shapes is in [data/soi_crossing.search.json](data/soi_crossing.search.json).

| Solver | Grid | Search result | Published design |
|---|---|---|---|
| FDTDX | 36.7 nm | 0.108 dB | 0.113 dB |
| FDTDX | 27.5 nm | 0.110 dB | 0.112 dB |
| Meep 1.36 (run by hand) | 36.7 nm | 0.136 dB | 0.125 dB |
| Meep 1.36 (run by hand) | 27.5 nm | 0.121 dB | 0.119 dB |

**Result: level.** The designs differ by 0.002 dB, less than the solvers do. Meep's values are still falling with the grid.

**Correction.** The first version of this page gave 0.119 and 0.129 dB for FDTDX. Those runs, and the losses in the journal, used a mirror plane at y = 0 to halve the work. FDTDX puts a conducting wall there, where the field is largest; on a 55 nm grid it raised a splitter's loss from 0.19 to 0.92 dB. The adapter no longer uses that plane, and the tables above were computed without it. The search, which then used Nelder-Mead, has not been repeated yet.

## Limits

- Outputs must leave to the east, so no bends yet.
- The minimum feature is checked at the stations of each strip and between a strip and its mirror image, not at the corners where strips meet.
- Losses below about 0.02 dB cannot be resolved.
- The search is local and has no gradients. The core has vertical walls and no slab, so it does not describe lithium niobate or tantalate ribs.
- Results do not enter a PDK, a circuit or a layout, and nothing has been fabricated.
