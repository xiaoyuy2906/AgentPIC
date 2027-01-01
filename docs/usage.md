# Using AgentPIC

## Commands and designs

```sh
pnpm --silent agentpic design designs/mzi.json        # compile → layout → simulate → verify → report.html; --json for scripts
pnpm --silent agentpic verify <run_id>                # re-check persisted artifacts
pnpm --silent agentpic history [name]                 # earlier versions, newest first
pnpm --silent agentpic diff <run_id> <run_id>         # what changed in the design and in the results
pnpm --silent agentpic restore <run_id> new.json      # bring an earlier design back; never overwrites
pnpm --silent agentpic compile designs/ring.json      # typed, semantically validated IR only
pnpm --silent agentpic flatten examples/cascaded_mzi.hierarchy.json
pnpm --silent agentpic shape-layout GOAL RESULT        # GDS and report of a finished shape search
pnpm run acceptance --specification designs/mzi_cascade_target.json --output runs/acceptance
```

| Design file | What it exercises |
|---|---|
| `mzi`, `mzi_tunable`, `mzi_target` | Arm imbalance, phase-shifter metal and terminals, target-driven phase search |
| `mzi_cascade`, `mzi_cascade_tunable`, `mzi_cascade_target` | Module hierarchy, port-anchored placement, multi-variable tuning |
| `ring`, `ring_target` | Feedback topology, resonance measurement, aligning a drop resonance to 1550 nm |
| `mzi_cascade_offset` | Offset stages whose links are auto-routed together as a bundle |
| `waveguide_chain` | Arbitrary port names and order, an automatically routed S-shaped waveguide |
| `power_split` | One coupler drawn for a 70/30 split |
| `coupler` | Simulation without any layout plan |
| `mzm`, `mzm_low_voltage` | Voltage-driven modulators on lithium niobate, with electrodes and pads |
| `mzm_ltoi`, `mzm_ltoi_100g`, `mzm_ltoi_fast` | The same modulator on lithium tantalate |

A design contains:

- `circuit`: a flat netlist or a module hierarchy of primitives, plus `port_order` for the S-matrix.
- `layout` (optional): `placements` (absolute or anchored to another instance's port), `routes` (declared Manhattan steps, or none to let GDSFactory's router choose), `bundles` of routes kept at a common separation, and `constraints` on measured lengths. Without it, layout checks report `not_run`.
- `tuning` (optional): power targets over phase-shifter variables, solved by bounded SciPy search.
- `measurements` (optional): spectral features such as complete resonances between two ports.

Process facts live in a PDK data file named by the design's `pdk` field (default `pdks/sin_demo_v1.json`; `pdks/lnoi400.json` and `pdks/ltoi300.json` are thin-film lithium niobate and tantalate assembled from the public Luxtelligence stacks): layers, rules, materials, cross-sections with mode models and geometry sources, electrodes with modulation models, and components with ports, cells, compact-model versions, validity ranges and the source of every value ([ADR-008](architecture.md#adr-008-the-pdk-is-data-with-sources)).

The full contract is in [docs/interfaces.md](interfaces.md). To add a device, write a generator in `designs/templates.ts`, run `pnpm run generate`, and add golden-reference tests; to add a process, add a PDK file. If either needs an engine change, the engine is missing a generic capability.

## Interfaces

`pnpm --silent agentpic serve --port 8000` starts the HTTP API and, at `http://127.0.0.1:8000/`, a page that lists the newest designs and their reports and refreshes itself; `mcp` starts the MCP stdio server. Both use the same Zod contracts and runtime.

| HTTP | MCP | Purpose |
|---|---|---|
| `GET /v1/capabilities` | `get_capabilities` | Supported primitives, backends and limits |
| `POST /v1/compile` | `compile_pic` | Design → validated Engineering IR |
| `POST /v1/circuits/flatten` | `flatten_circuit` | Hierarchy → primitive circuit with source paths |
| `POST /v1/validate` | `validate_circuit` | Validate an Engineering IR |
| `POST /v1/simulations` | `simulate_circuit` | IR → SAX result and verification (no layout) |
| `POST /v1/designs` | `design_pic` | Full persisted workflow |
| `GET /` (a web page) | `list_runs` | Earlier versions, newest first |
| | `compare_runs` | What differs between two runs |
| `GET /v1/runs/{id}` | `get_run` | Persisted run |
| `POST /v1/runs/{id}/verify` | `verify_run` | Re-verify artifacts and hashes |
| `GET /v1/runs/{id}/artifacts/{name}` | `agentpic://runs/{id}/{name}` | JSON, CSV, SVG or binary GDS |

Invalid structure or semantics return 422 with the failing checks; a completed transport does not imply a verified design. The service is trusted-local, without authentication.

## Verification and its limits

TypeScript checks references, port occupancy and compatibility, topology, the layout plan, extracted connectivity, port alignment, measured lengths and layout constraints. Python checks the full SAX matrix against independent dense network elimination, spectral sampling adequacy, reciprocity, passivity and, for lossless models, power balance, then reopens the GDS with KLayout for connectivity, width, spacing, bend radius and metal geometry, and runs pin-based LVS: connectivity re-extracted from physical pins, pins backed by real geometry, and no crossing waveguides. Electro-optic lines are also rebuilt from the PDK and compared with the drawn electrodes and guides.

These checks verify the solver, the netlist and the geometry against the **stated compact models**. The models themselves rest on a ladder of physics evidence (ADR-009): circuits are solved by SAX, and fields by [FDTDX](https://github.com/ymahlau/fdtdx) or a local finite-difference mode solver. The SiN strip's neff = 1.63804 and ng = 2.0552 at 1550 nm come from stored FDTDX evidence. The lithium niobate ribs and electrodes come from a mode solver and a quasi-static field solver, each checked against analytic references before its result is accepted. Every run checks the evidence of the models it uses (`mode_characterization`, `modulation_characterization`) and lists models still without it (`electromagnetic_characterization`): the ideal MMI coupler has none yet. Measurement validation and foundry signoff are always `not_run`, and phase-shifter designs report electrical-to-phase calibration as `not_run`.

```sh
uv sync --group em       # optional: field and mode solvers
uv run --group em python -m agentpic.characterize_modulator lnoi400 cpw_15_4
```

Fibre tips are covered in [fibre coupling](fibre-coupling.md). See [models and verification](models-and-verification.md).

A separate physics workflow (`pnpm --silent agentpic physics examples/straight_waveguide.json`) runs a planar TE slab benchmark with independent dispersion evidence; see [physics verification](physics-verification.md).

## Adding a device

**Adding a device must not change compiler, simulation, verification or layout code.** A design is data; the engine knows primitives (`ideal_coupler`, `waveguide`, `phase_shifter`, `electro_optic_line`), placement, routing and generic checks, never a device family. `core/tests/architecture.test.ts` enforces this. Device knowledge lives in `designs/templates.ts` and in tests, the way a CPU is an input to digital EDA tools rather than a code path inside them. See [ADR-007](architecture.md#adr-007-designs-are-data-engines-never-name-a-device).

## Development

```sh
pnpm run generate        # designs/*.json, JSON Schema, Python models and the capability table
pnpm run typecheck && pnpm run format:check && pnpm test
uv run ruff check src tests && uv run ruff format --check src tests && uv run pytest -q
```

CI regenerates all generated files and rejects drift, runs both test suites on Python 3.12 and 3.13, and runs HTTP + MCP acceptance for every design file. To read the code, start with [docs/structure.md](structure.md). Architecture decisions are in [docs/architecture.md](architecture.md), the plan in [docs/roadmap.md](roadmap.md), progress in [docs/progress.md](progress.md), and earlier milestone records in [docs/history](history/README.md). MIT licensed; dependencies keep their own licenses.
