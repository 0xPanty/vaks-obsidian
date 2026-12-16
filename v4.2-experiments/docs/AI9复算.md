# 零新增调用复算

只在新副本的 work/ai9-fullwiki 运行。基线 87b1e2417d0f17707d469f68d3d37a385d94987c，首轮前提交 a983f9c76c6f926ce9a55a82f7632b540b738f94，约定摘要 810e7eb3a324dd56b671d66d34e7abb3ff78cedfa145e2f32e5cbc13d5d3eb23。结果提交可查 `git log -1 -- docs/AI9短报.md`。没有远程。对外部目录仅使用既有 Python 环境。

## 复核入口

从本副本根目录执行，下列命令先核对受控改动，再在空目录重建代码并附上本批原账。普通重放只需在本副本直接运行最后三条 Python 命令。默认模式无通道回退，删除或改写一份回执都会报错。临时目录可留作对照。

```sh
set -eu
PY="$PWD/../vaks-obsidian-v2-20261213/.venv/bin/python"
git diff --name-only 87b1e24 HEAD
git diff --exit-code a983f9c HEAD -- lab/ai9_cases.py lab/ai9_guard.py lab/ai9_trial.py docs/AI9约定.md
OUT=$(mktemp -d "$PWD/.ai9-export.XXXXXX")
git archive HEAD | tar -x -C "$OUT"
cp -R AI5交付 "$OUT/"
cd "$OUT"
"$PY" -B -m unittest tests.test_ai9_full42 tests.test_ai9_audit42
"$PY" -B -m lab.ai9_trial
"$PY" -B -m lab.ai9_audit > rebuilt.md && diff -u docs/AI9逐例.md rebuilt.md
```

## 记录和计分

- [预登记](AI9约定.md)和[冻结键](../lab/ai9_cases.py)给出材料、时序、所问、必要依据和判据。[总账](../AI5交付/总账.json)包含各项目分组、物理实耗及本批各文件摘要。目录 AI5交付 沿用本机通道名称，按仓库约定不进 Git，只复制这一个新副本里的同名目录即可。它不依赖 AI7 或 AI8 的旧原账。带 sha 的记录按 payload 规范 JSON 字节计，非文件哈希。
- [全读](../AI5交付/全读/)下的 drum 和 isle 分别指剧场与联刊。sources 保存全部原件、初次定位锚、版本和本期有效性。wire 内为实际请求、输出、终态、时间、工具与用量回执。BC 表示共用。检查输入可确认模型只有本项目当时原文且无答案键。每轮依次看前一轮 after、build 或 update、第四轮 beforeLint 与 lint、beforeAsk、answers、可选 file、after。Markdown 为模型页合卷，JSON 是按页原值。events 含操作顺序、页增量、核验前的标记和逐件结果。timing 单列本地耗时。
- [重放](../lab/ai9_trial.py)重建每一次输入、页面和分叉，复核回执的终态、用量、唯一会话、授权、VAKS 定位与有效目录，对比全账。复算耗时采用实跑计时文件，不用本次重放耗时替换。临时镜像每时点重新从已到原件同步，非生产开销估计。引文对应单行原件，以全行定位，没有做文字蕴含判断。普通页名、未按约定包围的编号或未标的论断可能漏查。
- [逐例表](AI9逐例.md)用[人工编码](../lab/ai9_read.py)和[计分脚本](../lab/ai9_audit.py)生成。正文、页修订、复用、引用例外由开发者核读，绑定原账，离线只复算和审计，不能替代独立重判。评语从未发回模型。提示中 used 非必填，未指明页不能据相同答案判定复用。
- 实跑时在首提交完成后，使用同一解释器依次调用 `-B -m lab.ai9_trial --seal` 和 `-B -m lab.ai9_trial --live`。这是记录，不是复核步骤。既有批次拒绝再次实跑。
