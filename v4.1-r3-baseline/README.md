# VAKS 4.1 修订 3 · 本机隔离开发版

2026 年 12 月 14 日　[交付记录](交付记录.md) · [程序清单](sealed.sha256) · [完整复测](reports/release.log) · [固定样本复演](演示知识联想.command)

**本版允许主动找线索、检查判断是否需要暂停、跟踪复核及查阅经审推论。** 事实的来源、推论的成立条件和本次问题是否适用是三件事。系统不会把相似文档、助手的成功自评或历史推论直接升格为事实。外部复核属于受信任操作，署名不具备独立身份认证能力。

原实验环境中的 4.1 修订 3 重放目录为 `<VAKS_LAB>/vaks-obsidian-v4.1-r3-20261214`（本公开仓对应 `v4.1-r3-baseline/`）。61 项 `sealed.sha256` 的 SHA-256 为 `d5b46b1cbc099402fe9caeb23cad668c4b93743a98fcbcd20deb5f53c0430c98`。原始基线见 [base42.sha256](base42.sha256)，原仅在历史目录 4.1 修订 2（`<VAKS_LAB>/vaks-obsidian-v4.1-r2-20261214`，未纳入本公开仓）中核基线。本公开版已移除指向本机私有环境与冻结样本的软链接（`.venv`、`models`、`data/snapshot`）及私有评测目录（`study/`），故 `sealed.sha256` 可完整通过校验，而历史整包清单 `delivery.sha256` 仅作归档参考。没有复制大模型、稀疏索引或正式笔记。**独立索引和分区只供试验，请勿与其他版本的进程混写。** 保留了旧检索和试验程序，新的总入口为 `vaks.flow`。没有接全局窗口、后台监听或正式 Obsidian。

**试验限制**　请用全新临时分区，勿沿用修订 2 的既有判断或缓存。旧版曾漏停，升级程序不会替旧审批重新签发凭据。建议当前继续默认直查，相关提案按需核对，不要自动应用。

## 最快验证

在本目录执行，临时演示不写真实笔记。原成本演示 measure41 期望油画记录可自动保留，本次实测误停，保留原样及[失败记录](reports/measure41.r2contract.log)。measure43 记录额外核查，未改原评分。开发测试命令与版本说明见[交付记录](交付记录.md)。

```sh
shasum -a 256 -c sealed.sha256
shasum -a 256 -c delivery.sha256
.venv/bin/python -B -m lab.demo4
.venv/bin/python -B -m lab.measure43
.venv/bin/python -B -m unittest discover
```

## 接入方式

令 `VAULT` 指向测试 Markdown 副本，`RUN` 指向副本外全新私有索引目录。命令行的动作名放在参数最后，动作输入为标准输入中的一个 JSON 对象，输出为一行紧凑 JSON。以下命令只是示例。所有进程传相同的 `--domain`、`--bank` 和 `--run` 才共享该分区。

```sh
.venv/bin/python -B -m vaks.flow --run "$RUN" --domain 社团 --bank pilot sync --folder "$VAULT" --space 社团
.venv/bin/python -B -m vaks.flow --run "$RUN" --domain 社团 --bank pilot pending
.venv/bin/python -B -m vaks.flow --run "$RUN" --domain 社团 --bank pilot ask <lab/relay4/request.json
```

1. 首次 `sync` 登记基准，日后每次显式同步分析新增或修改。测试全库历史回填才用 `--bootstrap`。默认每份提案合计 1,600 字，可设 `--max-chars`。加 `--defer` 跳过新提案生成，仍维护依赖、暂停和候选状态。之后可用 `compare` 的 `ondemand` 在指定文档上临时取证。没有常驻任务补建这些提案。
2. `changed` 为变化文档 ID。检查 `proposals[].assessment` 的 `links`、`reasons`、`keep`。其中 `index` 仍是筛选前的原位置。要在返回的 `related` 里找对应引文，请使用从 0 开始的 `related_index`。值为 `null` 表示已被剔除。支持候选、线索、缺件、类比、冲突分别标作 `evidence_candidate`、`clue`、`gap`、`analogy`、`conflict`。审核时同时查补读原文和反证，初选问句不保证点齐必要文件。完全排除的候选在 `withheld`。缺少来源时不应自行补造事实。
3. `screening` 按判断或提案 ID 和文档 ID 记影响判据。原件、登记、更正或无法排除影响时暂停。仅在肯定性描述、明确主体与既有证明上下文等检查都满足时，狭窄的无关变更可保留判断。仍可用的待核提案在 `renewed`，原审批凭据随版本失效。`status`、`pending`、`history` 分开看当前状态、提案和历史，不把历史内容当现行答案。
4. **原件没变，变化与旧判断无关**，用 `recheck` 先传 `{"target":"D…"}`，陈旧提案可用 P 编号。核对所有新旧版本、原件、适用群体和时间。回执提供变更版本及散列和最新路径，历史正文需从另存的原件或版本库查证。确认无影响才用同一入口传 `{"target":"D…","token":"预览值","reviewer":"独立复核者","reason":"核实理由"}`。状态、上游或来源变化要重新预览。原件已失效、明确撤回、被替代或者审批依据实质改变时不能用这一动作复活判断。先核上游再核下游。缺历史资料时保留暂停。
5. **有新结论或原判断需要改写**，沿用 `preview` 和 `approve`。参考[首轮决定](lab/relay4/decision.json)与[更正决定](lab/relay4/revision.json)，用本次原件位置和本次提案 ID 重新组装。每个内层分支中的全部证据都要成立，外层分支仅允许范围和例外一致的完整替代。签署时传规范化 `decision`、预览 `token`、`reviewer`。同一事项修订用 `replaces` 指明上一版。另用 `withdraw` 传 `target`、`revision`、`reason`，分别驳回 P、撤回 D 或停用 L 与已登记同源副本。
6. **问答**用 `ask`，传 `question`、`topic`、`subject`。默认原文，出现 `knowledge.options` 后需独立核对范围。禁止自动照抄第一个选项。只有选定原事项和相同 `scope` 才有机会查阅原推论。即使返回 `reviewed`，仍有 `applicability_checked=false` 与 `fact_authority=false`。遇到过期、冲突、限定不明就回原件。修订 3 读取本地附带的 [jieba 词性子集](vaks/jieba-pos.json)，词表校验失败需恢复同版文件。问句词表只用来区分部分口语和限定词。影响筛查另用 [本地名词及形容词子集](vaks/jieba-nominal.zlib) 辅助判断简短的创作描述，任何一条描述无法完整识别时会暂停。正常问法也可能被标为 ambiguous。旧命令行 `strategy=off` 保持普通行为，可另加 `filter_drafts=true` 在预算装入前只跳过原本标为 `validity=draft` 的命中。过滤草稿不保证剩余内容有效。
7. 任务经验由 [pilot_mcp.py](pilot_mcp.py) 暴露 ask、check，显式 capture 才能 finish 存候选。外部复核通过后可指引原文，不能自动批准推论。4.1 差分出现后，4.0 不能打开这份经验库。

## 四路比较接口

`compare` 接收下列输入。返回统一格式的 `trigger`、`hits`、`used` 以及 `ok`、`fact_authority`，不批准或写入知识。普通检索用触发段作为查询，自身文档从结果排除。

```json
{"doc_id":"替换为 changed 中的文档 ID","method":"draft","selection_budget":1600,"budget":1600,"packet_budget":12000}
```

- 在两个相同的全新实验库同步相同资料。主动库用 `arrival` 读取当前未过期、未批准的提案。推迟库用 `fast`、`draft`、`ondemand`。分别为原检索、同序跳过已标草稿、临时运行相同关联筛选与补读。查询时补查不写材料。主动库没有可用提案时不补跑检索。
- `selection_budget` 应等于主动同步的 `--max-chars`。`budget` 限制触发原文一次加所有命中字符数。`packet_budget` 限制实际传出的完整 JSON 加末尾换行的 UTF-8 字节数。只按完整行段装入。若触发段本身都放不下，返回空包。比较前还要确认四组触发段摘要一致。多触发段、不同候选池、超过 256 篇后触发文档参与底层排序等都可能影响对照。
- 对照包只包含统一的原文层。完整同步提案还包含判据和审计信息，在后台开销中另计，不把证据包大小当成所有开销。整包预算不限制底层扫描，也不能直接换算成模型费用。
