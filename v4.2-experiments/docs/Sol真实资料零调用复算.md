# 零调用复算

使用本实验新副本的干净 Git 导出和同级开发 Python 环境。设 `SOL_RUN` 为本机私有实验目录，操作者从自己的受限交接定位。目录权限 700，原件定位、样本、原始请求答复与回执、逐次读页、样本判据及匿名评分人工改判表 600。该目录不入 Git。

```sh
test -d "$SOL_RUN"
PY="$PWD/../vaks-obsidian-v2-20261213/.venv/bin/python"
OUT=$(mktemp -d)
git archive HEAD | tar -x -C "$OUT"
cd "$OUT"
"$PY" -B -m unittest tests.test_ai9_full42 tests.test_ai9_audit42 tests.test_sol_realwiki
"$PY" -B -m lab.sol_realwiki "$SOL_RUN"
"$PY" -B -m lab.sol_realwiki_report "$SOL_RUN" > "$OUT/逐题.md"
diff -u docs/Sol真实资料逐题.md "$OUT/逐题.md"
```

默认禁止活调用。重建请求并逐请求核对正文摘要、全文回显、终态、预算用量和唯一线程。读取已保存单据恢复实答、维护和匿名评分，重新执行本地来源核验，再对账。重新质评时用本机源文件哈希和匿名编号比对原页定位、冻结判据和实际响应，用户身份和库路径不需要进入报告。模型评分复算负责还原原评分，语义仍由人工抽核。生成逐题表应用同一份私有改判表，保留原匿名评分统计。页保全关键词检查与前后清单另有本机 JSON，均未写入资料库。

无真实正式撤回或替代时，协议只证明已遇到有效来源的开关结果。报告独立标示有效性提醒的覆盖空白。
