# AgentPIC

**English** | [简体中文](README.zh-CN.md)

[![CI](https://github.com/xiaoyuy2906/AgentPIC/actions/workflows/ci.yml/badge.svg)](https://github.com/xiaoyuy2906/AgentPIC/actions/workflows/ci.yml)

**An open-source agent toolchain for photonic devices, built on TypeScript and Zod.** Tell an AI agent what you need; it writes a typed design, and AgentPIC compiles, simulates, lays out and checks it. The aim is universal: any photonic device, not one special family.

- **Zod first.** Every design, process file and search candidate is parsed by one set of Zod contracts and then compiled. What does not parse or compile is never simulated. JSON Schemas and Python models are generated from the same source.
- **Open source, local.** MIT licensed. Simulation, layout and checks run on your own computer, with no paid solver, API key or GUI.
- **Devices are data.** The engine never names a device, and a test enforces it. A new device made from supported primitives needs no engine change.
- **Checked, not assumed.** Every check reports `pass`, `fail` or an explicit `not_run`, and every process value names its source.

```
request → agent → JSON design → Zod → compiler → simulation + GDS → independent checks
```

A TypeScript core owns contracts, compilation, workflow and verification; Python backends run SAX, GDSFactory and KLayout. Agents connect through MCP, HTTP or the CLI.

### Where it stands

Universal is the goal, not yet the state. Four primitives work today (couplers, waveguides, phase shifters, electro-optic lines); they build interferometers, rings, filters and modulators. A separate loop searches planar shapes with local 3D simulation; its results do not feed circuits or layouts yet. Next are couplers with real loss and fibre couplers. Nothing has been fabricated or measured yet.

Compared with [Flexcompute's agent framework](https://github.com/flexcompute/autophotonicdesign), as read in December 2026:

| | AgentPIC | autophotonicdesign |
|---|---|---|
| Design format | JSON, checked by Zod and compiled | Python script edited by the agent |
| Field solver | Local | Tidy3D, a paid cloud service |
| Framework license | MIT | MIT |
| Automatic search | Modulator electrodes; planar shapes such as crossings | Bends, splitters, tapers, crossings, grating couplers and more |
| 3D device simulation | In the shape loop, with FDTDX on your own computer | Yes, on cloud GPUs |

Simulated locally with FDTDX, their published crossing gives 0.112 dB against the 0.111 dB they report; our searches ended level with it ([docs/shape-search.md](docs/shape-search.md)). More projects and a modulator comparison: [docs/comparison.md](docs/comparison.md).

## Electro-optic modulators

![Layout of the push-pull Mach-Zehnder modulator](docs/images/mzm-layout.png)

Five push-pull Mach-Zehnder modulators, two on 400 nm x-cut thin-film lithium niobate (LN) and three on 300 nm lithium tantalate (LT), built from the public [Luxtelligence stacks](https://github.com/Luxtelligence/lxt_pdk_gf). Each has a 2×2 coupler, a ground-signal-ground coplanar line with one guide in each gap, probe pads, and a second coupler. The line is commanded in volts.

| Design | Signal / gap, length | Vπ | Bandwidth, 50 Ω ends | Guide loss |
|---|---|---|---|---|
| `designs/mzm.json` | LN, 15 / 4 µm, 10 mm | 2.79 V | 24 GHz | 0.22 dB |
| `designs/mzm_low_voltage.json` | LN, 10 / 3 µm, 15 mm | 1.63 V | 12 GHz | 0.32 dB |
| `designs/mzm_ltoi.json` | LT, 22 / 6 µm, 10 mm | 3.27 V | 56 GHz | 0.50 dB |
| `designs/mzm_ltoi_100g.json` | LT, 15 / 5.85 µm, 8.5 mm | 3.73 V | **73 GHz** | 0.58 dB |
| `designs/mzm_ltoi_fast.json` | LT, 22 / 6 µm, 5 mm | 6.53 V | 135 GHz | 0.27 dB |

```sh
pnpm --silent agentpic design designs/mzm.json     # GDS, SVG preview, spectrum and verification report in runs/
```

![Cross-section of the lithium tantalate modulator with its simulated light and field](docs/images/cross-section-ltoi300.en.png)

The film is x-cut: the crystal's Z axis lies across the guides, along the applied field, which points in opposite directions in the two gaps ([the same view on lithium niobate](docs/images/cross-section-lnoi400.en.png)).

VπL comes from the full Pockels tensor overlap of a finite-element field and a finite-difference optical mode, with the ridge's 77° sidewalls included. From 60° to 90° Vπ changes by 0.7 %; 10 nm of etch depth changes it by 0.8 %.

`mzm_ltoi_100g` was found by a search loop. A goal file states the bandwidth, reflection and loss to meet; every candidate must parse and compile before it is simulated, and the winner enters the PDK only through the same acceptance criteria as any other electrode:

```sh
uv run --group em python -m agentpic.optimize_line goals/ltoi_100_gbaud.json
```

![Simulated electro-optic response of the five modulators](docs/images/mzm-frequency-response.png)

These are simulations, not measurements. On lithium niobate expect a fabricated Vπ about 20 % higher, since the foundry's own figure is higher. On lithium tantalate the foundry does not publish its metal, so 0.8 µm of gold is assumed; loss and bandwidth depend on it. Bandwidth includes the drawn pads and tapers between a 50 Ω source and load, but no dielectric or radiation loss and no probe, so it is optimistic; above 100 GHz it is an extrapolation. The optical circuit is simulated at a steady voltage; the lithium niobate couplers are ideal. All five layouts pass the foundry's KLayout DRC runsets with no violation, which is not a foundry sign-off; the runsets come from the foundry on request, and `uv run python scripts/drc.py <runset.lydrc> runs/<run>/design.gds` runs them. Tables, sweeps and limits are in [docs/eom-designs.md](docs/eom-designs.md). The loss column leaves the couplers out. The lithium tantalate 2×2 coupler was simulated in 3D with FDTDX: lengthening the foundry's cell from 67.5 to 69.5 µm cuts its simulated loss at 1550 nm from 0.41 to 0.10 dB, and the three tantalate designs use the longer cell. With both couplers they lose 0.70, 0.77 and 0.47 dB (`mzm_ltoi`, `_100g`, `_fast`).

## The rule

**Adding a device must not change compiler, simulation, verification or layout code.** A design is data; the engine knows primitives (`ideal_coupler`, `waveguide`, `phase_shifter`, `electro_optic_line`), placement, routing and generic checks, never a device family. `core/tests/architecture.test.ts` enforces this. Device knowledge lives in `designs/templates.ts` and in tests, the way a CPU is an input to digital EDA tools rather than a code path inside them. See [ADR-007](docs/architecture.md#adr-007-designs-are-data-engines-never-name-a-device).

## Install

Requires Node.js 22+, [pnpm](https://pnpm.io/installation) and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```sh
git clone https://github.com/xiaoyuy2906/AgentPIC.git
cd AgentPIC
pnpm install --frozen-lockfile
uv sync --locked
```

Python 3.12–3.13 is supported. Scientific requests execute the prepared environment directly and never install packages during calculations; propagate `UV_PROJECT_ENVIRONMENT` to API/MCP processes if you use it.

## Use

```sh
pnpm --silent agentpic design designs/mzi.json        # compile → layout → simulate → verify
pnpm --silent agentpic verify <run_id>                # re-check persisted artifacts
pnpm --silent agentpic compile designs/ring.json      # typed, semantically validated IR only
pnpm --silent agentpic flatten examples/cascaded_mzi.hierarchy.json
pnpm run acceptance --specification designs/mzi_cascade_target.json --output runs/acceptance
```

| Design file | What it exercises |
|---|---|
| `mzi`, `mzi_tunable`, `mzi_target` | Arm imbalance, phase-shifter metal and terminals, target-driven phase search |
| `mzi_cascade`, `mzi_cascade_tunable`, `mzi_cascade_target` | Module hierarchy, port-anchored placement, multi-variable tuning |
| `ring`, `ring_target` | Feedback topology, resonance measurement, aligning a drop resonance to 1550 nm |
| `mzi_cascade_offset` | Offset stages whose links are auto-routed together as a bundle |
| `waveguide_chain` | Arbitrary port names and order, an automatically routed S-shaped waveguide |
| `coupler` | Simulation without any layout plan |
| `mzm`, `mzm_low_voltage` | Voltage-driven modulators on lithium niobate, with electrodes and pads |
| `mzm_ltoi`, `mzm_ltoi_100g`, `mzm_ltoi_fast` | The same modulator on lithium tantalate |

A design contains:

- `circuit`: a flat netlist or a module hierarchy of primitives, plus `port_order` for the S-matrix.
- `layout` (optional): `placements` (absolute or anchored to another instance's port), `routes` (declared Manhattan steps, or none to let GDSFactory's router choose), `bundles` of routes kept at a common separation, and `constraints` on measured lengths. Without it, layout checks report `not_run`.
- `tuning` (optional): power targets over phase-shifter variables, solved by bounded SciPy search.
- `measurements` (optional): spectral features such as complete resonances between two ports.

Process facts live in a PDK data file named by the design's `pdk` field (default `pdks/sin_demo_v1.json`; `pdks/lnoi400.json` and `pdks/ltoi300.json` are thin-film lithium niobate and tantalate assembled from the public Luxtelligence stacks): layers, rules, materials, cross-sections with mode models and geometry sources, electrodes with modulation models, and components with ports, cells, compact-model versions, validity ranges and the source of every value ([ADR-008](docs/architecture.md#adr-008-the-pdk-is-data-with-sources)).

The full contract is in [docs/interfaces.md](docs/interfaces.md). To add a device, write a generator in `designs/templates.ts`, run `pnpm run generate`, and add golden-reference tests; to add a process, add a PDK file. If either needs an engine change, the engine is missing a generic capability.

## Interfaces

`pnpm --silent agentpic serve --port 8000` starts the HTTP API; `mcp` starts the MCP stdio server. Both use the same Zod contracts and runtime.

| HTTP | MCP | Purpose |
|---|---|---|
| `GET /v1/capabilities` | `get_capabilities` | Supported primitives, backends and limits |
| `POST /v1/compile` | `compile_pic` | Design → validated Engineering IR |
| `POST /v1/circuits/flatten` | `flatten_circuit` | Hierarchy → primitive circuit with source paths |
| `POST /v1/validate` | `validate_circuit` | Validate an Engineering IR |
| `POST /v1/simulations` | `simulate_circuit` | IR → SAX result and verification (no layout) |
| `POST /v1/designs` | `design_pic` | Full persisted workflow |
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

See [models and verification](docs/models-and-verification.md).

A separate physics workflow (`pnpm --silent agentpic physics examples/straight_waveguide.json`) runs a planar TE slab benchmark with independent dispersion evidence; see [physics verification](docs/physics-verification.md).

## Capabilities

`core/src/capabilities.ts` is the authoritative audit, served by `GET /v1/capabilities`, MCP `get_capabilities` and `pnpm --silent agentpic capabilities [--missing]`. Every implemented or partial entry names the tests that prove it, and a test fails if one of those tests does not exist. This table is generated from it.

<!-- capabilities:start (generated by pnpm run generate) -->
| Domain | Capability | Status | Limitation |
|---|---|---|---|
| contracts | `typed_shared_contracts` | ✅ implemented | Pre-1.0 contract; version 3.0 artifacts are not migrated from earlier versions. |
| design | `designs_are_data` | ✅ implemented | Four primitive kinds: coupler, waveguide, phase shifter and electro-optic line. |
| design | `hierarchical_netlists` | ✅ implemented | At most 32 levels and 10000 expanded primitives. |
| design | `semantic_validation` | ✅ implemented | Schema-valid but physically meaningless parameter combinations can still pass. |
| pdk | `pdk_as_data_with_sources` | ✅ implemented | A demonstration SiN PDK, and 400 nm thin-film LN and 300 nm thin-film LT PDKs assembled from the public Luxtelligence stacks; no foundry-issued PDK. |
| pdk | `anisotropic_electro_optic_materials` | 🟡 partial | Uniaxial Sellmeier indices, clamped permittivity and Pockels coefficients, rib cross-sections, optic-axis orientation and electrodes are sourced PDK data (x-cut thin-film LN and LT on the public Luxtelligence stacks); used by rib and modulator characterization for one crystal orientation only. |
| physics | `electro_optic_actuation` | 🟡 partial | Push-pull coplanar lines on x-cut film: steady voltage to phase and electrode absorption in circuits, with pads and tapers in the layout. A separate analysis gives the frequency response with pads, tapers and terminations, and a search finds electrodes for a bandwidth, reflection and loss goal; the circuit S-matrix itself is steady-state, and dielectric loss, probes and periodic electrodes are not modelled. |
| pdk | `foundry_pdk` | ❌ missing | No foundry PDK or rule deck; cspdk and ubcpdk ship only placeholder compact models. |
| simulation | `s_parameter_circuit_solver` | ✅ implemented | SAX frequency domain only; reciprocal compact models; couplers are ideal unless the PDK states simulated powers, and propagation loss is uniform. |
| simulation | `independent_network_reference` | ✅ implemented | Shares the compact-model equations with SAX: it checks the solver, not the physics. |
| simulation | `spectral_sampling_and_resonances` | ✅ implemented | Resonance measurement finds peaks only, at half of the peak power. |
| simulation | `loss_bend_and_dispersion_models` | ❌ missing | Only a uniform propagation loss stated by the PDK; no bend loss, and bends carry straight-guide phase; linear dispersion. |
| simulation | `time_domain_circuit` | ❌ missing | No transient or modulated-signal circuit simulation. |
| physics | `cross_section_mode_characterization` | 🟡 partial | The SiN strip is characterized by FDTDX with exact cell fill fractions; lithium niobate and tantalate ribs with sloped sidewalls use a local FDE solver checked against it. No bends and no roughness. |
| physics | `device_level_em_characterization` | 🟡 partial | Only the lithium tantalate 2x2 coupler: FDTDX powers at three wavelengths on two grids, without phase or reflection. Other couplers use ideal prescribed ratios. |
| physics | `planar_mode_experiment_loop` | ✅ implemented | Symmetric planar TE slab only. |
| physics | `electrothermal_actuation` | ❌ missing | Optical phase is commanded directly; no voltage, power or temperature-to-phase model. |
| layout | `placement` | 🟡 partial | Placement is declared (absolute or port-anchored); no automatic placer. |
| layout | `routing` | ✅ implemented | Manhattan routes with circular bends; no waveguide crossings, and no tapers outside the electro-optic line cell. |
| layout | `layout_versus_schematic` | ✅ implemented | Pin-based extraction with geometric evidence, not polygon device recognition. |
| layout | `design_rule_checks` | 🟡 partial | Demonstration width, spacing and bend-radius rules; no foundry rule deck. |
| layout | `length_backannotation` | ✅ implemented | Lengths only; bends are not given separate phase or loss. |
| optimization | `phase_target_tuning` | ✅ implemented | Bounded local search over at most four phases; no global optimality or feasibility proof. |
| optimization | `geometry_inverse_design` | 🟡 partial | Local search over a few widths and positions with 3D FDTDX; east-facing outputs only, vertical walls, no slab, about 0.02 dB accuracy. Results do not enter a PDK or a layout. No adjoint gradients. |
| verification | `evidence_provenance_and_integrity` | ✅ implemented | Local SHA-256 inventory; not a signed attestation. |
| verification | `variability_and_yield` | ❌ missing | No automatic process variation, corners, Monte Carlo or yield; one offline sweep of rib angle, etch depth and width is recorded in docs/eom-designs.md. |
| verification | `measured_reference_comparison` | ❌ missing | No measured reference data in the repository. |
| verification | `measurement_validation_and_signoff` | ❌ missing | Designs are not validated against measurements of themselves, and there is no foundry signoff. |
| integration | `http_mcp_cli` | ✅ implemented | Trusted-local service without authentication or multi-tenant isolation. |
| integration | `long_running_jobs` | ❌ missing | Requests are synchronous; FDTDX characterization runs only as an offline command. |
<!-- capabilities:end -->

## Development

```sh
pnpm run generate        # designs/*.json, JSON Schema, Python models and the capability table
pnpm run typecheck && pnpm run format:check && pnpm test
uv run ruff check src tests && uv run ruff format --check src tests && uv run pytest -q
```

CI regenerates all generated files and rejects drift, runs both test suites on Python 3.12 and 3.13, and runs HTTP + MCP acceptance for every design file. To read the code, start with [docs/structure.md](docs/structure.md). Architecture decisions are in [docs/architecture.md](docs/architecture.md), the plan in [docs/roadmap.md](docs/roadmap.md), progress in [docs/progress.md](docs/progress.md), and earlier milestone records in [docs/history](docs/history/README.md). MIT licensed; dependencies keep their own licenses.
