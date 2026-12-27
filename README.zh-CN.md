# AgentPIC

[English](README.md) | **简体中文**

[![CI](https://github.com/xiaoyuy2906/AgentPIC/actions/workflows/ci.yml/badge.svg)](https://github.com/xiaoyuy2906/AgentPIC/actions/workflows/ci.yml)

面向 AI 智能体的光子芯片设计工具（EDA）。通过命令行、HTTP 或 MCP 提交一份设计文件，即可得到编译后的网表、SAX 仿真结果、GDSFactory 生成的真实 GDS 版图，以及一份验证报告。报告中每项检查都明确标为 `pass`（通过）、`fail`（失败）或 `not_run`（未执行）。

**TypeScript 核心**负责数据格式、编译、流程和验证，**Python 后端**负责运行 SAX、GDSFactory 和 KLayout。不需要图形界面，也不需要付费求解器。

## 电光调制器

![推挽式马赫-曾德尔调制器版图](docs/images/mzm-layout.png)

四个推挽式马赫-曾德尔调制器，两个采用 400 nm x 切薄膜铌酸锂（LN），两个采用 300 nm x 切薄膜钽酸锂（LT），工艺参数来自公开的 [Luxtelligence 工艺](https://github.com/Luxtelligence/lxt_pdk_gf)。每个器件依次为：2×2 耦合器、地-信号-地（GSG）共面传输线（两个间隙中各有一条光波导，两端有探针焊盘）、第二个耦合器。调制器直接用电压驱动。

| 设计 | 信号线宽 / 间隙，长度 | Vπ | 带宽（两端 50 Ω） | 波导损耗 |
|---|---|---|---|---|
| `designs/mzm.json` | 铌酸锂，15 / 4 µm，10 mm | 2.79 V | 25 GHz | 0.22 dB |
| `designs/mzm_low_voltage.json` | 铌酸锂，10 / 3 µm，15 mm | 1.63 V | 14 GHz | 0.32 dB |
| `designs/mzm_ltoi.json` | 钽酸锂，22 / 6 µm，10 mm | 3.27 V | 58 GHz | 0.50 dB |
| `designs/mzm_ltoi_fast.json` | 钽酸锂，22 / 6 µm，5 mm | 6.53 V | 137 GHz | 0.27 dB |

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

![四个调制器的仿真电光频率响应](docs/images/mzm-frequency-response.png)

- 电路仿真使用恒定电压和理想耦合器。
- 四个版图都通过了代工厂的 KLayout DRC 规则（0 处违规），但这不等于代工厂签核。规则文件需向代工厂申请，运行方法：`uv run python scripts/drc.py <规则文件.lydrc> runs/<run>/design.gds`。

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
| `mzm_ltoi`、`mzm_ltoi_fast` | 同样结构的钽酸锂调制器 |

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
| 🟡 部分实现 | 电光调制（仅恒定电压）、截面模式仿真、设计规则检查、元件摆放 |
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
