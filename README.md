# VAKS · 能追溯和修订的本地知识库

**[VAKS Personal 4.4.0](v4.4.0-personal/README.md)** 是当前个人版。用 Obsidian 写笔记，有新资料时可以回查哪些项目、旧结论和方法需要重看。原件保留，修改有历史，复核由你确认。

[架构与运行说明](v4.4.0-personal/README.md) · [虚构示例](v4.4.0-personal/示例库/首页.md) · [工作经历与更正](v4.4.0-personal/程序/工作经历.md)

在 macOS 上使用 Python 3.11 或更高版本，从仓库根目录运行离线自检。无需模型或真实笔记。

```sh
cd v4.4.0-personal
./启动工作台.command --check
```

日常使用请先把整个个人版目录复制到 Git 仓库外的私有位置。离线复核不会调用 AI。选择 AI 功能时，需要单次授权，笔记内容可能发送给模型服务商。

## 仓库结构

| 路径 | 定位与内容 | 证据边界 |
|---|---|---|
| [`v4.4.0-personal/`](v4.4.0-personal/) | 个人知识工作台、轻量 Wiki、引用复核、版本留档、工作经历 1.1、虚构示例与测试 | 本机按需运行。没有后台定时研究或自动批准写回 |
| [`VAKS_STATUS.md`](VAKS_STATUS.md) | 项目公开状态总览（脱敏版），记录从早期试用到 4.1 R3 的演进脉络、核心取舍、验收结论与遗留问题 | 区分独立盲测验收与开发者自测 |
| [`v4.1-r3-baseline/`](v4.1-r3-baseline/) | **唯一走完独立盲测验收的 4.1 R3 本地底座**，含核心引擎（`vaks/`）、对照与演示脚本（`lab/`）、观鸟社虚构演示样例（`lab/relay4/`）、本地 Web 与采集扩展（`web/`、`extensions/`）、MCP 桥接（`pilot_mcp.py`）、单元测试（`tests/`）、上游开源调研（`research/`）及公开测试记录（`reports/`） | 已完成独立盲测验收，结论为**仅建议保留作隔离研究版**（新限制拦截改善，但无关误停与正常同义问法拦截仍然严重） |
| [`v4.2-experiments/`](v4.2-experiments/) | **4.2 后续隔离对照实验代码与公开短报**（基于工作树 `work/sol-note-pairs` 已追踪的干净文件导出），覆盖第五轮精确纠错、AI1–AI9（主动联想、批量联想、自主发现、连续修订、主动研究与导航、动态选材、轻量 Wiki、复查提示、全读对照）及 Sol 系列（真实公开出版物 Wiki 来源核验、真实版本更正、AI 思考写回配对实验）的代码、虚构测试样例与 `docs/` 短报 | **隔离开发自测，未封版、未做独立盲测验收**；所有未证明稳定优于原文直查或轻量 Wiki 的机制均默认关闭 |

## 4.1 和 4.2 的历史实验范围

1. **独立盲测验收 vs. 隔离开发自测**：
   - 仅 `v4.1-r3-baseline/` 经历了由独立验收窗口保管未公开新题与金标的盲测验收；详细汇总见 [`VAKS_STATUS.md`](VAKS_STATUS.md) 与 [`v4.1-r3-baseline/交付记录.md`](v4.1-r3-baseline/交付记录.md)。
   - `v4.2-experiments/` 中的所有 AI1–AI9 及 Sol 配对实验均属于隔离开发自测（见 `v4.2-experiments/docs/` 下各轮短报与预登记约定），不能视作独立盲测结论或直接推广到正式知识库。
2. **默认策略**：
   - 日常事实问答默认直接检索并核对原文；已审推论始终带有 `fact_authority=false` 与适用性提醒，不自动替代原文。
   - 提前入库联想、旧观点正文注入、后台主动研究与自动写回等机制均未在对照中证明稳定胜过按需直查或轻量 Wiki，均保持默认关闭。
3. **公开脱敏与校验清单说明**：
   - 为安全对外公开，本仓库剔除了所有本机环境软链接（`.venv`、`models`、`data/snapshot`）、私有样本评测目录（`study/`、`acceptance/`、`holdout*`、`qa*`）及实模原始对话回执目录（`*交付/`）。
   - 文本与历史日志中的本机绝对路径和内部会话 ID 已替换为相对路径或通用占位符 `<VAKS_LAB>`。
   - `v4.1-r3-baseline/sealed.sha256` 对应的 **61 项核心运行程序与词表文件未做任何修改，可完整通过 SHA-256 校验**；历史整包清单（如 `v4.1-r3-baseline/delivery.sha256`、`v4.2-experiments/docs/交付清单-*.md`）仅保留作归档参考，因公开脱敏已剔除私有评测目录并替换了说明文档中的绝对路径，请以各子目录 `README.md` 与脱敏说明为准。

## 4.1 和 4.2 离线复跑命令

以下命令均仅使用仓库内自带的虚构样例与标准库 / 本地 Python 3 环境，**不需要联网、不需要真实模型密钥，也不会修改正式笔记**。建议显式设置临时工作目录，避免在仓库内残留运行产物。

### 1. 复跑 `v4.1-r3-baseline`（核心底座）

```sh
cd v4.1-r3-baseline

# 核对 61 项核心运行程序密封校验清单（应全部 OK）
shasum -a 256 -c sealed.sha256

# 运行观鸟社虚构演示（入库同步 -> 提案审核 -> 跨进程查询 -> 后续禁令暂停 -> 修订）
python3 -B -m lab.demo4

# 运行核心离线单元与集成测试（4.0/4.1 核心套件 105 项全通过）
python3 -B -m unittest \
  tests.test_flow4 tests.test_flow41 tests.test_relations41 \
  tests.test_alignment41 tests.test_inventory4 tests.test_proofs4 \
  tests.test_links tests.test_portable tests.test_mcp

# 如运行全量 unittest discover：公开版共 355/358 项离线通过，
# 其余 3 项（test_feedback.py、test_timeline.py 中的早期回放检查）依赖已剔除的私有目录 study/pilot/。
```

也可以在临时目录中手动体验 `vaks.flow` 命令行主入口：

```sh
TMP_RUN="$(mktemp -d)"
cd v4.1-r3-baseline
python3 -B -m vaks.flow --run "$TMP_RUN" --domain 社团 --bank pilot sync --folder lab/relay4 --space 社团
python3 -B -m vaks.flow --run "$TMP_RUN" --domain 社团 --bank pilot pending
python3 -B -m vaks.flow --run "$TMP_RUN" --domain 社团 --bank pilot ask < lab/relay4/request.json
rm -rf "$TMP_RUN"
```

### 2. 复跑 `v4.2-experiments`（后续实验分支）

```sh
cd v4.2-experiments

# AI4 离线演示（使用临时虚构原件与确定性回调）
python3 -B -m lab.ai4_demo
python3 -B -m lab.ai4_pro_demo

# AI5 离线验证（同件改旧开新与账本核验）
python3 -B -m lab.ai5_owner twin
python3 -B -m lab.ai5_owner

# 运行 4.2 核心回归测试示例
python3 -B -m unittest tests.test_flow41 tests.test_sol_note_pairs
```

> 注：仓库内部分历史 `.command` 脚本与文档中出现 `../vaks-obsidian-v2-20261213/.venv/bin/python` 或 `.venv/bin/python`，在本公开仓中直接替换为本机 `python3`（Python 3.10+ 即可，核心离线演示与单测不依赖第三方重量级模型）即可运行。涉及密集向量/重排模型的旧实验脚本则需另行准备对应依赖。

## 许可与致谢

- 个人版保留 [PyYAML 许可](v4.4.0-personal/程序/yaml/LICENSE)、[OpenCC-Python 许可](v4.4.0-personal/程序/opencc/LICENSE.txt) 和 [词典声明](v4.4.0-personal/程序/opencc/NOTICE.txt)。
- 词性及名词子集词表提取自开源分词工具 [jieba 0.42.1](https://pypi.org/project/jieba/0.42.1/)，附带原始 MIT 许可文件（`v4.1-r3-baseline/vaks/jieba-LICENSE.txt`、`v4.2-experiments/vaks/jieba-LICENSE.txt`）。
- 机制设计与对照参考的公开论文和开源仓库清单见 [`v4.1-r3-baseline/research/refs.md`](v4.1-r3-baseline/research/refs.md) 与 [`v4.2-experiments/docs/社区与仓库调研.md`](v4.2-experiments/docs/社区与仓库调研.md)。
