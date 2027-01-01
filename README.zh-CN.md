# AgentPIC

[English](README.md) | **简体中文**

**用一句话设计光子芯片。** 你用平常的话告诉 AI 想要什么，AI 写出设计，AgentPIC 负责检查、仿真、画出芯片版图（GDS），再检查结果，全部在你自己的电脑上完成。

```
你的一句话 → AI 智能体 → 设计 → 检查 → 仿真 → GDS 版图 → 报告
```

Python 负责计算，使用开源求解器；TypeScript 和 Zod 负责检查所有输入和输出。

![AgentPIC 生成的调制器版图](docs/images/mzm-layout.png)

## 试一试

需要 [Node.js 22+](https://nodejs.org)、[pnpm](https://pnpm.io/installation)、[uv](https://docs.astral.sh/uv/getting-started/installation/)，以及一个编程智能体，例如 [Claude Code](https://claude.com/claude-code) 或 Codex。求解器免费，在本地运行。

```sh
git clone https://github.com/xiaoyuy2906/AgentPIC.git
cd AgentPIC
pnpm install --frozen-lockfile
uv sync --locked
claude
```

然后直接说：

> 设计一个钽酸锂调制器，切换电压低于 3 V，给我看版图和仿真结果。

AI 会写好设计、运行，并给你一页 `report.html`。对这个要求，得到的是 11 毫米长的调制器，切换电压 **2.88 V**，光损耗 0.93 dB：

<img src="docs/images/report-example.png" width="620" alt="报告页：芯片版图、设计参数和仿真光谱">

旁边的 `design.gds` 是版图，用 [KLayout](https://www.klayout.de) 打开。不合理的设计（比如长度是负数）还没仿真就会被拒绝。

**不用 AI 也能试：** 运行现成的例子 `pnpm --silent agentpic design designs/mzm_ltoi_100g.json`

## 可以让它设计什么

| 器件 | 仿真 | 版图（GDS） |
|---|---|---|
| 电光调制器 | ✅ | ✅ |
| 干涉仪、多级滤波器 | ✅ | ✅ 演示工艺 |
| 环形谐振器 | ✅ | ✅ 演示工艺 |
| 任选比例的分光器，7 % 到 98 %；用加热器可在一段波段内保持 10 % 到 90 % | ✅ | ✅ 演示工艺 |
| 波导布线 | ✅ | ✅ |
| 用耦合器、波导、移相器和调制段拼出的新电路 | ✅ | ✅ |
| 交叉波导、1×2 分束器 | ✅ 各有一个现成例子；新形状要做较慢的三维搜索 | ✅ 不对应具体代工厂工艺 |
| 光纤耦合器 | 目前只有尖端宽度 | 还没有 |
| 调相位的加热器 | ✅ 功率和温度 | ✅ 演示工艺 |
| 双波长复用器 | ✅ | ✅ 演示工艺 |
| 偏振器件、更多通道的复用器 | 还没有 | 还没有 |
| 激光器、探测器 | 还没有 | 还没有 |

例如：“设计一个在 1550 nm 谐振的环形滤波器”，或“做一个两级干涉仪，把 1550 nm 的光按 80/20 分开”。

## 已经设计好的调制器

用电压控制的光开关（电光调制器），采用铌酸锂和钽酸锂：

| 设计 | 切换电压 | 带宽 | 光损耗 |
|---|---|---|---|
| `mzm` | 2.79 V | 24 GHz | 0.49 dB |
| `mzm_low_voltage` | 1.63 V | 12 GHz | 0.59 dB |
| `mzm_ltoi` | 3.27 V | 56 GHz | 0.70 dB |
| **`mzm_ltoi_100g`**，自动搜索得到 | 3.73 V | **73 GHz** | 0.77 dB |
| `mzm_ltoi_fast` | 6.53 V | 135 GHz | 0.47 dB |

**这些都是仿真结果，还没有流片，也没有实测**，带宽偏乐观。局限见 [docs/eom-designs.md](docs/eom-designs.md)（英文）。`designs/` 里还有干涉仪、环形谐振器和耦合器。

## 它会改进自己的搜索方法

AI 阅读以往的搜索记录，然后改写搜索程序。裁判用 TypeScript 写成：新版本的优势要明显大于运气，并且在没见过的题目上再赢一次，才会保留。

前六轮都没能证明有进步，第七轮通过了。每次搜索只做 20 次仿真时，在没见过的分束器上，新版本平均做到 0.15 dB 损耗，标准方法是 0.40 dB；在没见过的交叉波导上两者持平。这些是四次粗网格搜索的平均值，只用来比较搜索方法。超过 20 次时仍用原来的标准方法。[每一轮的记录，包括失败的](docs/shape-search.md#changing-the-search-itself)

## 直接出设计的程序

AI 还会写[把需求直接变成设计的小程序](challenges/README.md)，不用神经网络。程序先考十道随机题，AI 看哪里不合格再改写；正式考试的题目谁也挑不了。第一个程序能分开任意两个波长：第一版 10 题全错，改了一次后，冻结的程序 10 题全对。

同一个程序再遇到带随机制造误差的虚拟芯片，10 块里只有 5 块能调好。AI 看出原因，给两条臂各加一个加热器，新的冻结版本 10 块全部合格。[调制器程序](challenges/modulator_made/README.md)则把电压、带宽和损耗要求直接变成版图：第一版 10 块虚拟芯片合格 6 块，改了一次后合格 9 块。[环形滤波器程序](challenges/ring_filter_made/README.md)取出一个波长、放过两边的邻居：正式考试 10 块合格 9 块，另测 200 块合格 189 块。[四波长程序](challenges/four_wavelengths_made/README.md)把四个波长各送到自己的出口：正式考试 10 块全部合格。[分光器程序](challenges/splitter_made/README.md)在最宽 50 nm 的波段内保持指定的分光比例：正式考试 10 块全部合格。除调制器外，芯片做好后都要先调好加热器才能用。目前还没有真实芯片。你也可以自己考一次：`pnpm -s exam challenges/two_wavelengths_made my-seed`

## 接入其他 AI

[AGENTS.md](AGENTS.md) 告诉各种编程智能体怎么使用这个文件夹。其他程序可以通过 MCP（`pnpm --silent agentpic mcp`）或 HTTP（`pnpm --silent agentpic serve`）接入。

## 更多文档

- [使用说明](docs/usage.md)、[能力清单](docs/capabilities.md)（英文）
- [调制器](docs/eom-designs.md)、[三维形状搜索](docs/shape-search.md)（英文）
- [与其他项目的对比](docs/comparison.zh-CN.md)
- [代码结构](docs/structure.md)、[设计决策](docs/architecture.md)（英文）

MIT 许可证。发现问题请[提交 issue](https://github.com/xiaoyuy2906/AgentPIC/issues)，并附上设计文件和 `verification.json`。
