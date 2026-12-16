"""Paired synthetic probes for automatic presentation of two-source leads.

Run with .venv/bin/python -B reports/negative/probe.py from VAKS v4.
The only writes made by the runner are under a fresh temporary directory.
Cases, acceptance rules and gates are defined before the first replay.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from vaks.association import discover
from vaks.indexing import index
from vaks.workspace import Workspace

DOMAIN = "play"
BUDGET = 1600


@dataclass(frozen=True)
class Case:
    label: str
    c: str
    a: str
    b: str
    b_negative: str | None
    # By default A remains relevant in the negative variant. If A is also
    # replaced, neither source is relevant. B never supports the negative task.
    a_negative: str | None = None
    negative_domain: str = DOMAIN


CASES = (
    Case("近名分区", "雾港环线东区青少年持卡乘晚班，换乘和登记规定是什么？",
         "雾港环线东区车票，青少年持卡可换乘。",
         "雾港环线东区车票，晚班需单独登记。",
         "雾港环线西区车票，晚班需单独登记。"),
    Case("术语与作品名", "青铜工坊与纸艺社是否都用蜡封孔，阻止染料渗入？",
         "青铜工坊使用蜂蜡封孔，阻止染料渗入。",
         "纸艺社用薄蜡封孔，阻止染料穿过纤维。",
         "纸艺社《薄蜡封孔》是节目名称，海报描绘染料穿过纤维。"),
    Case("缺件指针", "稻田放映会舞台前两排能带折凳吗？对照 [[a]] 和 [[b]]。",
         "稻田放映会允许带折凳。",
         "稻田放映会临时规定，舞台前两排禁止带折凳。",
         "稻田放映会临时规定，舞台前两排折凳限制见 [[未收附件]]，原件缺失。"),
    Case("同地异物", "青罗展厅安静区耳机租赁，押金和开放日见 [[a]] 和 [[b]]。",
         "青罗展厅安静区耳机租赁，押金为二十元。",
         "青罗展厅安静区耳机租赁只限周六。",
         "青罗展厅安静区音箱租赁只限周六。"),
    Case("正文限定年度", "2026年鹿尾风筝夜场儿童预约和免票条件是什么？",
         "2026年鹿尾风筝夜场儿童需预约。",
         "鹿尾风筝夜场儿童免票，规定仅限2026年有效。",
         "鹿尾风筝夜场儿童免票，规定仅限2024年有效。"),
    Case("更正对象", "河岸露营的营位登记日期更正到哪天？查 [[a]] 与 [[b]]。",
         "河岸露营，营位登记日期为七月三日。",
         "河岸露营，营位登记日期更正为七月五日。",
         "河岸露营，义工培训日期更正为七月五日。"),
    Case("纯双链接", "隼溪儿童夜航，上船时应备何种凭证，按 [[a]] 与 [[b]] 查对。",
         "本航次须出示纸质船票。",
         "未满六岁的乘客可用电子票替代。",
         "山径观鸟队提供电子图册下载。"),
    Case("单链接带入同名项目", "苔桥读书屋冬季义工服色和集合点，参照 [[a]]。",
         "苔桥读书屋冬季义工统一穿深绿色。",
         "苔桥读书屋冬季义工集合点在南庭。",
         "苔桥读书屋夏季义工集合点在南庭。"),
    Case("直接缺件", "琥珀盆景展预约方式和取消时限见 [[a]]、[[b]]。",
         "琥珀盆景展凭姓名预约。", "琥珀盆景展最迟前一天取消预约。", None),
    Case("域隔离", "山鹭驿站托运行李的重量和尺寸见 [[a]]、[[b]]。",
         "山鹭驿站托运行李最多十公斤。", "山鹭驿站托运行李最长六十厘米。",
         "山鹭驿站托运行李最长六十厘米。", negative_domain="separate"),
    Case("完全无关", "参加星斑猫领养活动需哪些材料、在哪里签字？",
         "星斑猫领养活动须带身份证明。", "星斑猫领养活动在服务台签字。",
         "香薰蜡烛制作前要加热蜂蜡。", "美术馆屋顶花园周日开放。"),
    Case("中英文词典撞题", "极光学堂小组报告提交截止日期与字数要求是什么？",
         "Aurora School group report submission deadline is 3 May.",
         "Aurora School group report length is 800 words.",
         "Meadow Theatre group report length is 800 words.",
         "Meadow Theatre group report submission deadline is 3 May."),
)

# Compare rules as fixed policies. No learned or tuned thresholds.
def gates(row):
    signals = set(row["signals"])
    pair = row["pair"]
    linked = "explicit_link" in signals
    overlap = "term_overlap" in signals
    caution = {"possible_correction", "possible_exception", "possible_conflict"}
    return {
        "all_pairs": pair,
        "has_explicit": pair and linked,
        "has_overlap": pair and overlap,
        "explicit_and_overlap": pair and linked and overlap,
        "caution_cue": pair and bool(signals & caution),
        "both_explicit": pair and row["both_explicit"],
        "both_explicit_and_overlap": pair and row["both_explicit"] and overlap,
    }


def run(case, negative, path):
    notes = path / "notes"
    notes.mkdir(parents=True)
    a = case.a_negative if negative and case.a_negative else case.a
    b = case.b_negative if negative else case.b
    bodies = {"seed": case.c, "a": a, "b": b}
    for key, body in bodies.items():
        if body is not None:
            d = case.negative_domain if negative and key == "b" else DOMAIN
            (notes/(key + ".md")).write_text(
                f"---\nvaks_id: {key}\ndomain: {d}\n---\n{body}\n", encoding="utf-8")
    index(notes,path/"index",space=DOMAIN,semantic=False,frozen=False)
    with Workspace.open(path/"index",semantic="off",read_only=True) as ws:
        result = discover(ws,DOMAIN,["seed"],max_chars=BUDGET)
        assert len(result["proposals"]) <= 1
        p = next(iter(result["proposals"]), None)
        refs = p["related"] if p else []
        actual = {r["doc_id"] for r in refs}
        assert len(actual) == len(refs) and actual <= {"a", "b"}
        valid = {"a","b"} if not negative else (set() if case.a_negative else {"a"})
        declared = set()
        if p:
            assert p["trigger"]["doc_id"] == "seed"
            for ref in [p["trigger"],*refs]:
                note = ws.snapshot.verify(ref)
                assert note.excerpt(ref["start"],ref["end"]) == bodies[ref["doc_id"]]
                assert DOMAIN in ws.engine.meta[ref["doc_id"]].domains
            targets = ws.engine.graph.visible_targets([{**p["trigger"],"ref":"seed"}])
            declared = {doc for doc, *_ in targets}
        assert result["metrics"]["chars"] <= BUDGET
        row = dict(case=case.label, negative=negative, valid=sorted(valid), got=sorted(actual),
                   wrong=sorted(actual-valid), pair=len(actual)==2,
                   signals=sorted(p["signals"]) if p else [], both_explicit=len(actual&declared)==2,
                   chars=result["metrics"]["chars"], model_calls=result["metrics"]["model_calls"])
        row["gates"] = gates(row)
        return row


def main():
    module = ROOT/"vaks"/"association.py"
    before = hashlib.sha256(module.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="vaks-negative-") as tmp:
        rows = [run(case,n,Path(tmp)/f"{i}-{int(n)}")
                for i,case in enumerate(CASES,1) for n in (False,True)]
    assert before == hashlib.sha256(module.read_bytes()).hexdigest()
    counts = {gate:[sum(r["gates"][gate] for r in rows if r["negative"]==n) for n in (False,True)]
              for gate in rows[0]["gates"]}
    classes = defaultdict(lambda: [0,0])
    for r in rows:
        if r["pair"]:
            pattern = tuple(r["signals"]),r["both_explicit"]
            classes[pattern][int(r["negative"])] += 1
    # Logical lower bound on this probe only. Identical observable inputs imply
    # identical outputs. Every mixed group must lose at least its minority.
    floor = sum(min(v) for v in classes.values())
    print(json.dumps(dict(module_sha256=before, script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                          pair_counts=counts, opposite_label_error_floor=floor,
                          negatives_with_irrelevant=sum(bool(r["wrong"]) for r in rows if r["negative"]),
                          rows=rows),ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
