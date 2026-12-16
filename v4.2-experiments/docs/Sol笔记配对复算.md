# 本机离线复核

仅开发自测。仓库基线 c6fc410，实验在 work/sol-note-pairs。原账存放在本机 `~/.local/share/vaks-sol-note-pairs-20261216`，不进 Git。副本根执行以下命令，使用同级既有 Python 3.11。省略原账时不具备实跑复算条件。

```sh
../vaks-obsidian-v2-20261213/.venv/bin/python -B -m unittest tests.test_sol_note_pairs tests.test_sol_revisions tests.test_sol_realwiki
../vaks-obsidian-v2-20261213/.venv/bin/python -B -m lab.sol_note_pairs "$HOME/.local/share/vaks-sol-note-pairs-20261216"
```

默认离线，缺回执立即停。切勿加 `--live`。实跑先用 `--stop before` 到问前阶段，手工核读文档落盘后才放行问答。回放按固定槽对照请求全文、原始回显摘要、线程身份和用量，重新组装分叉与问前页，重做 VAKS 原件核验和成本合计，逐个与原账比较。开发者判读可由原答核实，脚本不判语义。

- `plan.json` 固定题材、模型、材料、题面、判据文件与程序摘要。历史判断只见最初四件，回写才见第 5 件和当次原答。次日维护与答题只收到本组当前 Wiki 与全部模拟原件，新问题只进问答。
- `receipts/*-history.json` 和 `*-write.json` 的 output 即原答及自选写回。后续两个阶段用 `*-A-update.json`、`*-B-update.json` 和相应的 answer 文件，失败重试另加 -retry。对照 input 与 echo_sha 看全文是否送达。检查 thread_sha、auth_type、verified_model、verified_effort、verified_tier、previous_turns、tools_used 和 usage。
- `forks.json` 对照原始分叉，`before.json` 保存问前全文，`readthrough.json` 锁定首次核读文本摘要。old_checks、checks、answer_checks 三份 JSON 为原编号在当时档案中的可用性与锚点核验。未标方括号者另手查。无语义自动修订。
- 如要重新独立判读，先读预登记与材料，再读 `masked.json`。写好逐项判断后才看 `order.json`，数组从 1 开始对应匿名号。按 river 与 cloth 区分项目，1 和 2 是重复号，末字母是分组。A 无回写，B 有回写机会。
- `cost.json` 中 actual 按实际物理尝试合计。A、B 各含一次完整共享历史，B 另含可选写回决策。history、write、update、answer 是物理阶段小计，失败和重试为其中子集。cache 计数属于输入用量，不另加。elapsed_ms 为通道时间合计。wall_seconds 包括阶段间的本地工作和人工核读间隔。素材设计、人工判读、测试和本地核验均不向该订阅额外发请求。未计编排助手本身的会话成本。
