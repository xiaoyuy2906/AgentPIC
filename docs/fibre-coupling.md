# Light from a fibre into the chip

    uv run --group em python -m agentpic.fibre_tip goals/ltoi_fibre_tip.json

A goal names a PDK, a rib guide, the fibre's spot size, a range of tip widths, the width error of the process and the loss allowed. The core (`core/src/fibre-tip.ts`) checks it with Zod against the PDK and says which widths to solve. meow solves each mode, `src/agentpic/fibre_tip.py` integrates its overlap with a Gaussian beam, and the core picks the width whose loss stays lowest when the tip comes out wider or narrower by the error. It refuses scans that are incomplete or change by more than 0.03 dB on a finer grid.

Lithium tantalate, 120 nm slab in oxide, 1550 nm, spot 2.5 µm, error ±50 nm:

| Tip width | Loss | Worst within ±50 nm |
|---|---|---|
| 0.5 µm | 1.71 dB | 2.57 dB |
| 0.6 µm | 0.71 dB | 1.09 dB |
| **0.8 µm** | **0.32 dB** | **0.34 dB** |
| 1.0 µm | 0.45 dB | 0.49 dB |
| 2.0 µm | 0.78 dB | 0.78 dB |

The public Luxtelligence C-band cell has a 0.5 µm tip. That does not make it a poor design: a larger spot wants a narrower tip, and the spot it was made for is not stated in the file.

Not included: reflection at the facet, misalignment, the taper from the tip to the rib, and a layout. Estimates of the public taper with meow do not converge yet: they change with the number of modes and segments, so none is given here.
