# AgentPIC

[English](README.md) | **简体中文**

**让 AI 智能体设计光子芯片的开源工具。** 你用 JSON 描述器件，AgentPIC 负责检查、仿真、画出芯片版图（GDS），再检查结果，全部在你自己的电脑上完成。

```
JSON 设计 → Zod 检查 → 仿真 → GDS 版图 → 检查 → 报告
```

Python 负责计算，使用开源求解器；TypeScript 和 Zod 负责检查所有输入和输出。

![AgentPIC 生成的调制器版图](docs/images/mzm-layout.png)

## 试一试

需要 [Node.js 22+](https://nodejs.org)、[pnpm](https://pnpm.io/installation) 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。不需要账号、API 密钥或付费求解器。

```sh
git clone https://github.com/xiaoyuy2906/AgentPIC.git
cd AgentPIC
pnpm install --frozen-lockfile
uv sync --locked
pnpm --silent agentpic design designs/mzm_ltoi_100g.json
```

终端会显示设计和仿真结果，并给出 `report.html` 的路径。**打开这个网页**，就能看到芯片图、光谱、关键数字和检查结果。同一文件夹里还有：

| 文件 | 内容 |
|---|---|
| `design.gds` | 版图文件，用 [KLayout](https://www.klayout.de) 打开 |
| `spectrum.csv` | 每个出口有多少光 |
| `verification.json` | 每项检查的结果：`pass`、`fail` 或 `not_run` |

**看它切换：** 复制设计文件，把 `voltage_v` 改成 `0` 再运行，光从 `out1` 出来；改成 `3.7294`，光换到 `out0`。

**看它拒绝：** 把 `length_um` 改成 `-5`，还没仿真就会被拦下。

给脚本用时加 `--json`。运行测试：`pnpm test` 和 `uv run pytest -q`。

## 已经设计出什么

用电压控制的光开关（电光调制器），采用铌酸锂和钽酸锂：

| 设计 | 切换电压 | 带宽 | 光损耗 |
|---|---|---|---|
| `mzm` | 2.79 V | 24 GHz | 0.22 dB* |
| `mzm_low_voltage` | 1.63 V | 12 GHz | 0.32 dB* |
| `mzm_ltoi` | 3.27 V | 56 GHz | 0.70 dB |
| **`mzm_ltoi_100g`**，自动搜索得到 | 3.73 V | **73 GHz** | 0.77 dB |
| `mzm_ltoi_fast` | 6.53 V | 135 GHz | 0.47 dB |

\* 不含两个耦合器，这两个设计里的耦合器仍是理想模型。

**这些都是仿真结果，还没有流片，也没有实测**，带宽偏乐观。局限见 [docs/eom-designs.md](docs/eom-designs.md)（英文）。`designs/` 里还有干涉仪、环形谐振器和耦合器。

## 给 AI 智能体使用

`pnpm --silent agentpic mcp` 启动 MCP 服务，`pnpm --silent agentpic serve` 启动 HTTP 服务。

## 更多文档

- [使用说明](docs/usage.md)、[能力清单](docs/capabilities.md)（英文）
- [调制器](docs/eom-designs.md)、[三维形状搜索](docs/shape-search.md)（英文）
- [与其他项目的对比](docs/comparison.zh-CN.md)
- [代码结构](docs/structure.md)、[设计决策](docs/architecture.md)（英文）

MIT 许可证。发现问题请[提交 issue](https://github.com/xiaoyuy2906/AgentPIC/issues)，并附上设计文件和 `verification.json`。
