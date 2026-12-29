# AgentPIC

**English** | [简体中文](README.zh-CN.md)

[![CI](https://github.com/xiaoyuy2906/AgentPIC/actions/workflows/ci.yml/badge.svg)](https://github.com/xiaoyuy2906/AgentPIC/actions/workflows/ci.yml)

**An open-source toolchain that lets AI agents design photonic chips.** You describe a device in JSON. AgentPIC checks it, simulates it, draws the chip layout (GDS) and checks the result, all on your own computer.

```
JSON design → Zod checks → simulation → GDS layout → checks → report
```

Python computes, with open-source solvers. TypeScript and Zod check everything that goes in and comes out.

![Layout of a modulator made by AgentPIC](docs/images/mzm-layout.png)

## Try it

You need [Node.js 22+](https://nodejs.org), [pnpm](https://pnpm.io/installation) and [uv](https://docs.astral.sh/uv/getting-started/installation/). No account, API key or paid solver.

```sh
git clone https://github.com/xiaoyuy2906/AgentPIC.git
cd AgentPIC
pnpm install --frozen-lockfile
uv sync --locked
pnpm --silent agentpic design designs/mzm_ltoi_100g.json
```

It prints the design and its simulation results, and the path of `report.html`. **Open that page**: the chip, its spectrum, the key numbers and the checks. Beside it:

| File | What it is |
|---|---|
| `design.gds` | The layout itself; opens in [KLayout](https://www.klayout.de) |
| `spectrum.csv` | How much light leaves each output |
| `verification.json` | Every check: `pass`, `fail` or `not_run` |

**See it switch.** Copy the design file, set `voltage_v` to `0` and run it: the light leaves at `out1`. Set it to `3.7294`: the light moves to `out0`.

**See it refuse.** Set `length_um` to `-5`: it is rejected before anything is simulated.

For scripts, add `--json`. Run the tests with `pnpm test` and `uv run pytest -q`.

## What it has designed

Voltage-driven light switches (electro-optic modulators) on lithium niobate and lithium tantalate:

| Design | Voltage to switch | Bandwidth | Light lost |
|---|---|---|---|
| `mzm` | 2.79 V | 24 GHz | 0.22 dB* |
| `mzm_low_voltage` | 1.63 V | 12 GHz | 0.32 dB* |
| `mzm_ltoi` | 3.27 V | 56 GHz | 0.70 dB |
| **`mzm_ltoi_100g`**, found by automatic search | 3.73 V | **73 GHz** | 0.77 dB |
| `mzm_ltoi_fast` | 6.53 V | 135 GHz | 0.47 dB |

\* without its two couplers, which are still ideal in these designs.

**These are simulations. Nothing has been fabricated or measured**, and the bandwidths are optimistic. The limits are in [docs/eom-designs.md](docs/eom-designs.md). `designs/` also holds interferometers, rings and couplers.

## Use it from an AI agent

`pnpm --silent agentpic mcp` starts an MCP server, and `pnpm --silent agentpic serve` an HTTP one.

## More

- [Usage](docs/usage.md): commands, design format, interfaces, adding a device
- [Capabilities](docs/capabilities.md): what works and what is missing
- [Modulators](docs/eom-designs.md) and [shape search in 3D](docs/shape-search.md)
- [Comparison with other projects](docs/comparison.md)
- [Code structure](docs/structure.md) and [design decisions](docs/architecture.md)

MIT licensed. Found something wrong? [Open an issue](https://github.com/xiaoyuy2906/AgentPIC/issues) with the design file and `verification.json`.
