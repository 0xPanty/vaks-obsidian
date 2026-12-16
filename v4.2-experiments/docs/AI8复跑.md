# AI8 冻结与复跑凭据

AI7 公开分支 work/ai7-wiki 的 41827d597eb9b0ee12b662ebdf8821bfeb4aad18，以本机 Git 无硬链接隔离复制。AI8 位于 work/ai8-refresh，无远程。全部样本来自自编虚构资料和 AI7 公开案例。未接正式资料、独立验收或日常入口。实跑前先封存文件和全部判据，再并行完成本地开发检查。首提交 7c717cf475cf887d518a3438e02ea7704eb2229f。判断由开发者逐例核读，没有新增评分模型。

|阶段|锁定 SHA-256|
|---|---|
|AI7 公开总账|2270e47287c4ed9e33086519233ee47931b45fe4e4c22c544eb5e09228082277|
|织样旧初版快照|493beec78641dbf89f91076cb350c85e1410f5d211128227dee2777251b5d339|
|主计划|9e3b416e69d48d241248d26c3fcd3b84f94a63f82e6a427b89bb7d839797ece8|
|第八次中断|4f90766f07ca1f9acb0b86dbbd91d164be9330439d86f9332ffb12e7c6f34717|
|仅续未发项|35d0ff112acf16509e6c50c72dbe4c2db8d171db6ce35d0e0b7e9dbafa955018|
|第十九次中断兼页账|b4f742b192636e634f50aa947ea048f65ba1b1ffad0e434748f0e4d6171133b6|
|问前人工页判及收尾入口|bac5306f83cc894c421c662cdc0a4e5c106126bd763588b8fa760a379fca5adc|
|最终总账|275c1786b36c4835ff78a903b242f6c02697214e96162b142864117387bdd998|

## 本机干净导出，离线复核

原始回执只在新副本的 AI5交付，沿用既有通道目录名，未入 Git。增量目录下 q、p 为初版，q1A 等为时点与组，Markdown 是提问前成页。对应 JSON 含当前全文和定位；带 -qa 的文件为实答，wire 保存逐次输入输出、失败和计量。SHA 指封存 payload 的规范序列化摘要，文件级摘要另见总账。以下从本副本根目录运行，不会发请求。

```sh
set -e
PY="$PWD/../vaks-obsidian-v2-20261213/.venv/bin/python"
EXPORT=$(mktemp -d)
git archive HEAD | tar -x -C "$EXPORT"
cp -R AI5交付 "$EXPORT/"
cd "$EXPORT"
"$PY" -B -m unittest tests.test_ai7_wiki42 tests.test_ai7_audit42 tests.test_ai8_refresh42 tests.test_ai8_finish42
"$PY" -B -m lab.ai8_close
"$PY" -B -m lab.ai8_audit | diff - docs/AI8逐例.md
```

先按原请求和旧页逐字重建两轮中断，再校验问前判读与封存页，逐次重放实际答题请求、核对有效目录和总账。评语绑定固定账，不能套用到新输出。校验不需打开旧副本。此前另在 AI7 的干净导出复制公开 AI5交付，重放 lab.ai7_wiki 并将 lab.ai7_audit 与 docs/AI7逐题.md 比较，25 次、84,838 token，一致。

## 本批实际执行顺序

只用于说明记录，不要对本账重新提交调用。在新的空副本复制 AI7 公开增量前 loom0.json 为 AI5交付/织样初版.json。以同一 Python 执行 lab.ai8_refresh --seal、--learn。第 8 次 q3 B 在字符 617 报 JSON Extra data。保存首账后，执行 lab.ai8_finish --seal、--learn，读取已封存部分，继续未发项。第 19 次 loom3 A 在字符 866 同样失败。原通道因该案例已有失败拦下 loom3 B，未发送。两个错误都是 pages 后多了右括号，模型终态和用量完整，未修复、未重试，未计作有效页。保留两张中断账和 complete=false。最后写定 AI8页判.md，lab.ai8_close --ask 只问有完整成对页的 7 个时点。三个入口仅对应本次记录的三个阶段，后两者绑定确切中断摘要；其他新批次应从原入口的 --seal、--learn 开始，若正常结束，在写定页判后用原入口 --ask，不能沿用本次判读。

每次由原通道校验 Codex 0.178.0-alpha.5、ChatGPT 登录、gpt-5.6-luna、medium、default、临时只读、无工作区/历史/工具/外部检索。没有金额字段可换算费用。共享初版全额计入两组，物理只计一次。旧 loom0 历史编写为 1 次、3,701 token、20.405 秒，只作已存输入，不属新批。两次中断没有完整阶段墙钟，逐次毫秒含启动与传输，开发检查并行可能影响用时。
