# AgentPIC

**English** | [简体中文](README.zh-CN.md)

[![CI](https://github.com/xiaoyuy2906/AgentPIC/actions/workflows/ci.yml/badge.svg)](https://github.com/xiaoyuy2906/AgentPIC/actions/workflows/ci.yml)

**Design photonic chips by describing them to an AI agent.** Say what you need in plain words. The agent writes the design; AgentPIC checks it, simulates it, draws the chip layout (GDS) and checks the result, all on your own computer.

```
your words → AI agent → design → checks → simulation → GDS layout → report
```

Python computes, with open-source solvers. TypeScript and Zod check everything that goes in and comes out.

![Layout of a modulator made by AgentPIC](docs/images/mzm-layout.png)

## Try it

You need [Node.js 22+](https://nodejs.org), [pnpm](https://pnpm.io/installation), [uv](https://docs.astral.sh/uv/getting-started/installation/) and a coding agent such as [Claude Code](https://claude.com/claude-code) or Codex. The solvers are free and run locally.

```sh
git clone https://github.com/xiaoyuy2906/AgentPIC.git
cd AgentPIC
pnpm install --frozen-lockfile
uv sync --locked
claude
```

Then ask, in any language:

> Design a lithium tantalate modulator that switches below 3 V. Show me the layout and the simulation.

The agent writes the design, runs it and gives you one page, `report.html`. For this request, an 11 mm modulator that switches at **2.88 V** and loses 0.93 dB:

<img src="docs/images/report-example.png" width="620" alt="Report page with the chip layout, the design values and the simulated spectrum">

The layout is beside it as `design.gds`, which opens in [KLayout](https://www.klayout.de). A design that makes no sense, such as a negative length, is refused before anything is simulated.

**Without an agent**, run a finished example: `pnpm --silent agentpic design designs/mzm_ltoi_100g.json`

## What you can ask for

| Component | Simulation | Layout (GDS) |
|---|---|---|
| Electro-optic modulators | ✅ | ✅ |
| Interferometers and multi-stage filters | ✅ | ✅ demonstration process |
| Ring resonators | ✅ | ✅ demonstration process |
| Power splitters with a chosen ratio, 7 to 98 %; 10 to 90 % held over a band with heaters | ✅ | ✅ demonstration process |
| Waveguide routes | ✅ | ✅ |
| New circuits made of couplers, waveguides, phase shifters and modulator lines | ✅ | ✅ |
| Waveguide crossings, 1×2 splitters | ✅ one finished example of each; new shapes by slow 3D search | ✅ not tied to a foundry process |
| Fibre couplers | tip width only | not yet |
| Heaters that tune the phase | ✅ power and temperature | ✅ demonstration process |
| Two-wavelength multiplexers | ✅ | ✅ demonstration process |
| Polarization devices, multiplexers for more channels | not yet | not yet |
| Lasers, detectors | not yet | not yet |

For example: *"Design a ring filter with a resonance at 1550 nm"* or *"Make a two-stage interferometer that splits 1550 nm light 80/20."*

## Modulators designed so far

Voltage-driven light switches on lithium niobate and lithium tantalate:

| Design | Voltage to switch | Bandwidth | Light lost |
|---|---|---|---|
| `mzm` | 2.79 V | 24 GHz | 0.49 dB |
| `mzm_low_voltage` | 1.63 V | 12 GHz | 0.59 dB |
| `mzm_ltoi` | 3.27 V | 56 GHz | 0.70 dB |
| **`mzm_ltoi_100g`**, found by automatic search | 3.73 V | **73 GHz** | 0.77 dB |
| `mzm_ltoi_fast` | 6.53 V | 135 GHz | 0.47 dB |

**These are simulations. Nothing has been fabricated or measured**, and the bandwidths are optimistic. The limits are in [docs/eom-designs.md](docs/eom-designs.md). `designs/` also holds interferometers, rings and couplers.

## It improves its own search

An AI agent reads the record of past searches and rewrites the search program. A judge written in TypeScript keeps the new version only if it wins by more than luck, and wins again on tasks it has never seen.

After six rounds without a proven gain, the seventh was kept. With 20 simulations per search, the new version reached 0.15 dB of loss on an unseen splitter where the standard method reached 0.40 dB; on an unseen crossing the two were level. These are averages of four searches on a coarse grid that only ranks search methods. Longer searches still use the standard method. [Every round, including the failures](docs/shape-search.md#changing-the-search-itself)

## Programs that design

The agent also writes [short programs that turn a request into a design](challenges/README.md) at once, without a neural network. It sits an exam of ten random tasks, reads what failed and rewrites the program; the final exam uses tasks nobody can choose. The first one separates any two wavelengths: its first version passed 0 of 10, and after one revision the frozen program passed 10 of 10.

Then the same program met virtual chips with random fabrication errors, and only 5 of 10 could be made to work. The agent saw why, put a heater on each arm, and the next frozen version passed 10 of 10. The [modulator program](challenges/modulator_made/README.md) turns a voltage, a bandwidth and a loss into a layout: 6 of 10 chips worked as made at first, 9 of 10 after one revision. The [ring filter program](challenges/ring_filter_made/README.md) drops one wavelength and lets its neighbours pass: 9 of 10, and 189 of 200 further chips. The [four-wavelength program](challenges/four_wavelengths_made/README.md) sends each of four wavelengths to its own output: 10 of 10. The [splitter program](challenges/splitter_made/README.md) keeps a stated share of the light over up to 50 nm: 10 of 10. All but the modulator need their heaters set after fabrication. No real chip has been made yet. Sit an exam yourself: `pnpm -s exam challenges/two_wavelengths_made my-seed`

## Connect another agent

[AGENTS.md](AGENTS.md) tells any coding agent how to use this folder. Other programs can connect through MCP (`pnpm --silent agentpic mcp`) or HTTP (`pnpm --silent agentpic serve`).

## More

- [Usage](docs/usage.md): commands, design format, interfaces, adding a device
- [Capabilities](docs/capabilities.md): what works and what is missing
- [Modulators](docs/eom-designs.md) and [shape search in 3D](docs/shape-search.md)
- [Comparison with other projects](docs/comparison.md)
- [Code structure](docs/structure.md) and [design decisions](docs/architecture.md)

MIT licensed. Found something wrong? [Open an issue](https://github.com/xiaoyuy2906/AgentPIC/issues) with the design file and `verification.json`.
