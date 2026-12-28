# AgentPIC

[English](README.md) | **简体中文**

[![CI](https://github.com/xiaoyuy2906/AgentPIC/actions/workflows/ci.yml/badge.svg)](https://github.com/xiaoyuy2906/AgentPIC/actions/workflows/ci.yml)

**开源的光子器件智能体工具链，以 TypeScript 和 Zod 为核心。** 告诉 AI 你想要什么，AI 写出有严格格式的设计，AgentPIC 负责编译、仿真、画版图和检查。目标是通用：支持各种光子器件，而不只是某一类。

- **Zod 优先。** 设计、工艺文件和搜索方案都由同一套 Zod 格式检查，再经过编译。通不过的方案绝不进入仿真。JSON Schema 和 Python 模型也由它自动生成。
- **开源，本地运行。** 采用 MIT 许可证。仿真、版图和检查都在你自己的电脑上完成，不需要付费求解器、API 密钥或图形界面。
- **器件就是数据。** 引擎不认识任何具体器件，并有测试强制检查。用已支持的基本元件组成新器件时，不需要修改引擎。
- **检查结果明确。** 每项检查都标为 `pass`（通过）、`fail`（失败）或 `not_run`（未执行），每个工艺数值都注明来源。

```
需求 → AI 智能体 → JSON 设计 → Zod → 编译 → 仿真 + GDS → 独立检查
```

TypeScript 核心负责格式、编译、流程和验证，Python 后端运行 SAX、GDSFactory 和 KLayout。智能体可通过 MCP、HTTP 或命令行接入。

### 目前进展

通用是目标，现在还没有完全做到。目前支持四种基本元件：耦合器、波导、移相器和电光调制段，可以组成干涉仪、环形谐振器、滤波器和调制器。另有一个搜索循环，用本地三维仿真优化平面器件的形状，结果还没有接入电路和版图。接下来是带真实损耗的耦合器和光纤耦合器。项目还没有流片或实测。

与 [Flexcompute 的智能体框架](https://github.com/flexcompute/autophotonicdesign)对比（2026 年 12 月查看）：

| | AgentPIC | autophotonicdesign |
|---|---|---|
| 设计格式 | JSON，经 Zod 检查并编译 | 由智能体直接修改的 Python 脚本 |
| 场求解器 | 本地运行 | Tidy3D，付费云服务 |
| 框架许可证 | MIT | MIT |
| 自动搜索 | 调制器电极；交叉波导等平面形状 | 弯曲、分束器、锥形过渡、交叉、光栅耦合器等 |
| 三维器件仿真 | 已接入形状搜索，用 FDTDX 在本地运行 | 有，使用云端 GPU |

用 FDTDX 在本地仿真他们公开的交叉波导，得到 0.112 dB，他们公布的是 0.111 dB；我们的形状搜索与它打平（[docs/shape-search.md](docs/shape-search.md)，英文）。更多项目以及调制器的对比见 [docs/comparison.zh-CN.md](docs/comparison.zh-CN.md)。

## 电光调制器

![推挽式马赫-曾德尔调制器版图](docs/images/mzm-layout.png)

五个推挽式马赫-曾德尔调制器，两个采用 400 nm x 切薄膜铌酸锂（LN），三个采用 300 nm x 切薄膜钽酸锂（LT），工艺参数来自公开的 [Luxtelligence 工艺](https://github.com/Luxtelligence/lxt_pdk_gf)。每个器件依次为：2×2 耦合器、地-信号-地（GSG）共面传输线（两个间隙中各有一条光波导，两端有探针焊盘）、第二个耦合器。调制器直接用电压驱动。

| 设计 | 信号线宽 / 间隙，长度 | Vπ | 带宽（两端 50 Ω） | 波导损耗 |
|---|---|---|---|---|
| `designs/mzm.json` | 铌酸锂，15 / 4 µm，10 mm | 2.79 V | 24 GHz | 0.22 dB |
| `designs/mzm_low_voltage.json` | 铌酸锂，10 / 3 µm，15 mm | 1.63 V | 12 GHz | 0.32 dB |
| `designs/mzm_ltoi.json` | 钽酸锂，22 / 6 µm，10 mm | 3.27 V | 56 GHz | 0.50 dB |
| `designs/mzm_ltoi_100g.json` | 钽酸锂，15 / 5.85 µm，8.5 mm | 3.73 V | **73 GHz** | 0.58 dB |
| `designs/mzm_ltoi_fast.json` | 钽酸锂，22 / 6 µm，5 mm | 6.53 V | 135 GHz | 0.27 dB |

```sh
pnpm --silent agentpic design designs/mzm.json     # 在 runs/ 中生成 GDS、SVG 预览、光谱和验证报告
```

![钽酸锂调制器的横截面，含仿真的光场和电场](docs/images/cross-section-ltoi300.zh.png)

薄膜为 x 切：晶体的 Z 轴横跨波导，与外加电场平行；两个间隙中的电场方向相反（[铌酸锂版的横截面](docs/images/cross-section-lnoi400.zh.png)）。

VπL 由有限元电场与有限差分光模式的重叠积分得到，使用完整的 Pockels 张量，并计入脊波导 77° 的倾斜侧壁。侧壁角度从 60° 变到 90°，Vπ 只变化 0.7 %；刻蚀深度每变化 10 nm，Vπ 变化约 0.8 %。

**这些是仿真结果，不是实测数据：**

- 铌酸锂：代工厂自己给出的数值更高，因此实际芯片的 Vπ 预计会高约 20 %。
- 钽酸锂：代工厂没有公开金属种类和厚度，这里假设为 0.8 µm 厚的金；光损耗和带宽都与此有关。
- 带宽已计入版图中的焊盘和过渡段，以及 50 Ω 信号源和负载；没有计入介质损耗、辐射损耗和探针，所以仍偏乐观，100 GHz 以上属于外推。

`mzm_ltoi_100g` 由自动搜索得到：目标文件写明带宽、反射和损耗要求，每个方案必须先通过格式检查和编译才能仿真，最优方案还要通过与其他电极相同的精度验收才能写入工艺文件：

```sh
uv run --group em python -m agentpic.optimize_line goals/ltoi_100_gbaud.json
```

![五个调制器的仿真电光频率响应](docs/images/mzm-frequency-response.png)

- 电路仿真使用恒定电压；铌酸锂的耦合器仍是理想模型。损耗一栏不含耦合器。
- 钽酸锂的 2×2 耦合器已用 FDTDX 做三维仿真：把代工厂单元从 67.5 µm 加长到 69.5 µm，1550 nm 处的仿真损耗从 0.41 dB 降到 0.10 dB，三个钽酸锂设计都已改用加长版。计入两个耦合器后，`mzm_ltoi`、`mzm_ltoi_100g`、`mzm_ltoi_fast` 的总损耗分别为 0.70、0.77、0.47 dB。
- 五个版图都通过了代工厂的 KLayout DRC 规则（0 处违规），但这不等于代工厂签核。规则文件需向代工厂申请，运行方法：`uv run python scripts/drc.py <规则文件.lydrc> runs/<run>/design.gds`。

完整数据、参数扫描和局限见 [docs/eom-designs.md](docs/eom-designs.md)（英文）。

## 核心原则

**增加新器件时，不得修改编译、仿真、验证或版图代码。** 设计就是数据；引擎只认识基本元件（`ideal_coupler`、`waveguide`、`phase_shifter`、`electro_optic_line`）、摆放、布线和通用检查，不认识任何具体器件。器件知识放在 `designs/templates.ts` 和测试中，`core/tests/architecture.test.ts` 会强制检查这一点。

## 安装

需要 Node.js 22+、[pnpm](https://pnpm.io/installation) 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)，支持 Python 3.12–3.13。

```sh
git clone https://github.com/xiaoyuy2906/AgentPIC.git
cd AgentPIC
pnpm install --frozen-lockfile
uv sync --locked
```

## 使用

```sh
pnpm --silent agentpic design designs/mzi.json        # 编译 → 版图 → 仿真 → 验证
pnpm --silent agentpic verify <run_id>                # 重新检查已保存的结果
pnpm --silent agentpic compile designs/ring.json      # 只编译和校验
pnpm --silent agentpic serve --port 8000              # 启动 HTTP 接口
pnpm --silent agentpic mcp                            # 启动 MCP 服务
```

| 设计文件 | 内容 |
|---|---|
| `mzi`、`mzi_tunable`、`mzi_target` | 马赫-曾德尔干涉仪：臂长差、移相器、按目标功率自动调相 |
| `mzi_cascade` 系列 | 多级 MZI：模块层级、多变量调节、成组自动布线 |
| `ring`、`ring_target` | 环形谐振器：谐振测量、把谐振峰对准 1550 nm |
| `waveguide_chain` | 波导链：自动布线 |
| `coupler` | 单个耦合器：只仿真，不生成版图 |
| `mzm`、`mzm_low_voltage` | 电压驱动的铌酸锂调制器，含电极和焊盘 |
| `mzm_ltoi`、`mzm_ltoi_100g`、`mzm_ltoi_fast` | 同样结构的钽酸锂调制器 |

一份设计主要包括：

- `circuit`：有哪些元件，以及它们如何连接。
- `layout`（可选）：元件的位置、布线和长度约束。不写则不生成版图。
- `tuning`（可选）：目标输出功率和可调相位。
- `measurements`（可选）：需要检查的光谱特征，例如谐振峰。

工艺数据（图层、规则、材料、截面、电极和元件）放在 `pdks/` 中，每个数值都注明来源。详细格式见 [docs/interfaces.md](docs/interfaces.md)（英文）。

服务只适合在可信的本机环境中使用，没有身份验证。

## 验证及其局限

- **电路：** 用另一套独立的 NumPy 算法复核 SAX 结果，并检查互易性、无源性和光谱采样是否足够密。
- **版图：** 用 KLayout 重新打开 GDS，检查连接、线宽、间距、弯曲半径和金属形状，并核对版图与电路是否一致。
- **电光调制段：** 按工艺数据重建电极和波导，再与实际版图比较。

这些检查只能说明求解器、网表和版图符合**所给定的模型**，不能证明模型与真实芯片一致。理想耦合器还没有电磁仿真依据；实测验证和代工厂签核始终标为 `not_run`。

## 能力现状

| 状态 | 内容 |
|---|---|
| ✅ 已实现 | 电路编译、S 参数仿真、自动布线、版图与电路核对、相位调节、HTTP / MCP / 命令行 |
| 🟡 部分实现 | 电光调制（含频率响应和电极搜索；电路仿真仅支持恒定电压）、截面模式仿真、设计规则检查、元件摆放 |
| ❌ 未实现 | 时域仿真、热调模型、耦合器电磁仿真、弯曲损耗、逆向设计、良率分析、实测验证、代工厂 PDK |

完整清单见[英文版 README](README.md#capabilities)，它由代码自动生成。

## 开发

```sh
pnpm run generate        # 重新生成设计文件、JSON Schema、Python 模型和能力表
pnpm run typecheck && pnpm run format:check && pnpm test
uv run ruff check src tests && uv run ruff format --check src tests
uv run pytest -q
```

阅读代码请从 [docs/structure.md](docs/structure.md) 开始；架构决策见 [docs/architecture.md](docs/architecture.md)，计划见 [docs/roadmap.md](docs/roadmap.md)（均为英文）。本项目采用 MIT 许可证，各依赖保留各自的许可证。
