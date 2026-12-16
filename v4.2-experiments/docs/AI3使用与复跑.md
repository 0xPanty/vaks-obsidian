# AI3 使用与复跑

[打开试用页](../试用自主发现.html) · [研究取舍](AI3研究核对.md) · [数据和失败案例](AI3实测与设计.md)

## 直接试

在本地 AI3 目录双击 `试用自主发现.html`。页面只读内置的虚构实读数据，浏览和切换不发起网络请求。默认显示当时拿到纸艺课清单的一刻。

- 点“再加一条例外”，看谁可以不带纸。点“撤回材料清单”，看为什么不能再沿用数量。
- 点“联想对照”，在“乐队与幕布”里比较两段、三段以及“直接多读短原文会怎样”。高亮来自答题时的实际短引文。
- 点“同批更正”，看报名成功如何受到活动通知的限制。花市标签一栏还展示了额外分心的代价。
- 点“跨语种”，看正文里没出现中文检索词的两份英文旧笔记。第三个例子要克制，不能把编织的方法用来诊断排版。
- 在“跨语种”切到[加 100 份](../试用自主发现.html#noise)，对比六个情境的五种查法。点开评分理由可以查到 AI 实际使用的检索词、原句和没做到的地方。页面展示输入字节与调用数，未核算账单。
- 点“试验结果”，切换原始计分与去掉歧义题后的统计。等宽只约束上限，实际字数、调用数和字节各自计量。

## 现有隔离环境的本地命令

在本工作树根目录执行。复跑使用现有 Python 3.11 虚拟环境，本地 `.venv` 为已有环境的链接，没有把环境加入仓库。只读页面不依赖 Python。

```sh
./试用自主发现.command --demo
./试用自主发现.command --report
./试用自主发现.command --check
.venv/bin/python -B -m lab.noise42
.venv/bin/python -B -m unittest tests.test_discovery42 tests.test_trail42 tests.test_revisit42 tests.test_ai3_entry42 tests.test_discovery_trial42 tests.test_noise42
```

- `--demo` 用临时隔离文件重新走童书节的同批阅读和提问，结束后清理。离线重放只认输入摘要和字节都匹配的记录。
- `--report` 重建每个情境的原文、同步、提案、原文链接、答题输入和原判分，包含延迟重放。需要完整机器可读结果时用 `.venv/bin/python -B -m lab.discovery_trial42 --json`。
- `--check` 同时校验主试、连续复看、童书节、跨语种和混合资料记录，并要求重新生成的页面和交付页逐字节相同。
- `--live` 只用虚构的童书节资料。向标准输出逐行发出阅读请求，从标准输入逐行接收阅读者的 JSON 回复。等待宿主提供阅读者，不会自己连接任何供应商。其他命令都不需要人工填回复。
- 开发用 `.venv/bin/python -B -m lab.show_discovery42` 能重新生成本工作树的 HTML。用能加载 Playwright 的 Node 环境执行 `node lab/check_discovery42.cjs`，使用临时、离线、无账户浏览器核对交互。

## 接入本机阅读器

只操作已建立索引且已同步的试验副本。AI3 入口不做同步、监听、审批、写卡、发布或自动通知。调用方自行保管本地的待查问题和原文指针。可按需提供上次结果，不要把整个结果当作模型提示。

```sh
.venv/bin/python -B -m vaks.ai3 --run "$VAKS_TEST_RUN" --domain "$VAKS_TEST_DOMAIN" --bank pilot
```

启动一次只接一个操作。第一行由本地宿主写入 JSON。只把输出中 `request` 的值交给受信任的本机无工具阅读器。每次返回一个严格符合该轮说明的 JSON 对象加换行。最后一行 `result` 只给本地宿主。若看到参数错误或材料失效，先核对本次同步版本和原件，不能当成已经读取。

| 操作 | 首行示例或用法 | 作用 |
|---|---|---|
| discover | `{"operation":"discover","revision":2,"method":"active"}` | 数字须来自本次真实同步。一次最多 50 份。多篇默认 wide，想给初读者追问机会可选 active。单篇沿用 AI1 的有限补查。正式入口没有额外草稿轮 |
| find | `{"operation":"find","question":"下一次活动需要带纸吗？"}` | 只找可读原文，不请求 AI。可选上次返回的 links。默认最多八段、640 字 |
| ask | `{"operation":"ask","question":"能借什么办法？","purpose":"creative"}` | 默认用途 fact，创意用途才可以用已标成启发的联系。可选 links。只有显式提供 recheck 为真时，才允许对纯新增材料做一次逐份无关核对 |
| revisit | 传入 `operation` 为 `revisit`、前次的 `report` 对象和 `index` 数字 | 对应前次 findings 中从零起算的一条 question。新旧原件有不可核处就暂停。仅看新增资料能否补缺、限制或推翻，不授予事实权限 |

Python 宿主可直接复用 `vaks.ai3.run`。以下函数由调用方传入已完成同步的试验索引目录、资料域、编号和本机阅读回调。模型看不到宿主的参数和原文路径。

```python
from pathlib import Path
from vaks.ai3 import run
from vaks.notebook import Book
from vaks.workspace import Workspace

def inspect_trial(folder, domain, revision, read, question):
    with Workspace.open(Path(folder), read_only=True, semantic='off') as ws:
        book = Book(ws, domain, 'pilot')
        first = run(book, dict(operation='discover', revision=revision), read)
        if first['status'] != 'complete':
            return first, None
        later = run(book, dict(operation='ask', question=question,
                               links=first['links']), read)
        return first, later
```

宿主每次新同步后应重新打开当前试验索引。临时答案、待查问题与源材料分开保存并服从删除要求。上次报告含原文选段、问题和本地路径，撤回会阻断本系统下次返回的相关结果，不能抹掉调用方已经另存的副本。请单独管理历史记录。只有 `links` 可作不带正文和推论的导航指针，且必须来自可信宿主。普通哈希只能发现意外改动，不用于身份认证。

## 阅读边界与排错

- `complete` 说明流程结束，可以没有提案。单篇灵感和问题是 `idea_only`，多篇结果是 `pending_review`。源材料或回复无效可返回 `incomplete`、`unavailable` 或 `stale_batch`，不沿用此前片段。
- `sources` 只给原件。答复 `unverified` 是待核草稿，能定位引文不能证明推理必然成立。`needs_source_check` 表示前列可能有更正无法核读，肯定答复被挡下。没有任何原件时可能直接返回 `no_source`。
- `quiet` 和 `unresolved` 不触发提示。`possible_lead` 只是新线索。`needs_context` 含未核明的情境或限制，`conflict` 表示有分歧。`paused` 暂停复看。一个问题的回执绑定原话位置、问句、旧回执与本次版本；可在当前会话去掉重复提示。
- 查找允许两个用途。开放创意仍需要可试的方法和边界，不能作为现行事实。旧的模型文本不会参与新回答。旧问题只进入明确的复看操作。已标明 AI 摘要、机器生成、助手来源等文稿排除；未标记的转抄无法保证辨认。
- 所有路径保留 `fact_authority=false`、`usable_now=false`、`semantic_support_checked=false`。不要把答案回填成独立原件。不要向外部服务发送本地私人内容。内置开发记录器只用于本次公开虚构材料，普通接口与离线检查不会调用它。
