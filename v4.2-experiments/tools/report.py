"""Generate one private, self-contained HTML file from the frozen experiment records."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path

from study.score import source_lines, score, indexed
from vaks.common import ROOT,read_json,span,digest,atomic_write

TESTS=["study/unseen","study/round2/sealed","study/round3/sealed"]
NOTES=[
    "第一轮先测原问。另请只看到问题的规划者写关键词，分别给普通检索和 VAKS。规划者的时间没有计入。完整规划还给出场景和核对点。",
    "第二轮用本机模型选择性补英文词。普通同词使用同一份译词。原问、旧试用版、上次封存的 VAKS 都另跑。自动检索的排序也有变化，不能把提升全归功于翻译。",
    "第三轮固定自动译词和文件顺序，单独更换文件内的选段方式。新旧版本都跑完再对照答案。发布条件在看题前写定。",
    "从第三轮抽出 12 道题，双方都可自行找文件、换词、补读。辅助组先看第二轮自动模式的首次返回并计一次。每题上限 6 次。原文字数含重复查看及单列文件名的长度，不能直接换算成时间。",
    "另抽第三轮的 4 道双语、4 道回听、4 道多文档题。每组都可补查。首篇组先看第一份文件的原文和其余文件的路径，重查全文结果再算一步。候选路径计入字数，首篇也可能漏例外。这是独立的展示方式对照。"
]

def build_trial(version,docs):
    base=ROOT/TESTS[version-1 if version<4 else 2]
    folder=ROOT/"results"/("trim" if version==5 else "desk" if version==4 else f"trial-v{version}")
    questions=indexed(read_json(base/"queries.json"))
    targets=indexed(read_json(base/"gold.json"))
    a=read_json(folder/"answers.json")
    for path,sha in a["hashes"].items():
        if digest((ROOT/path).read_bytes())!=sha:
            raise ValueError("answer record changed "+path)
    byarm={}
    answers={}
    for row in a["items"]:
        answers[row["arm"],row["id"]]=row
    task=version>=4
    qids=sorted({r["id"] for r in a["items"]})
    def extract(e):
        meta,lines=docs[e["doc_id"]]
        text=span(lines,e["start"],e["end"])
        if text!=e.get("text",text):
            raise ValueError("quote changed")
        return dict(title=meta["title"],path=meta["relative_path"],start=e["start"],end=e["end"],text=text)
    def reference(k):
        t=targets[k]
        return dict(id=k,question=questions[k]["question"],category=t["category"],expected=t["expected"],
                    limits=t["constraints"],groups=[[extract(e) for e in group] for group in t["evidence_groups"]],
                    results={})
    rows={k:reference(k) for k in qids}
    auto_terms={}
    if version==1:
        auto_terms=indexed(read_json(base/"terms.json"))
    else:
        auto_terms=indexed(read_json((ROOT/"results"/f"trial-v{min(version,3)}")/"auto.words.json"))
    for key,stats in a["summary"].items():
        byarm[key]=dict(n=stats["all"]["n"],passed=stats["all"]["passed"],gap=stats["gap"]["passed"],
                        gaps=stats["gap"]["n"],scored=stats["answerable"]["n"],solved=stats["answerable"]["passed"])
        if not task:
            results=read_json(folder/(key+".json"))
            metrics=read_json(folder/(key+".score.json"))
            check=score(list(targets.values()),results,docs)
            if any(metrics[k]!=v for k,v in check.items()):
                raise ValueError("score differs "+key)
            raw=indexed(results)
            scores=indexed(metrics["per_query"])
            tm=read_json(folder/(key+".time.json"))
            byarm[key].update(files=metrics["summary"]["doc_top5_all"],evidence=metrics["summary"]["evidence_complete"],
                              median=round(tm["median_ms"]),p95=round(tm["p95_ms"]))
        else:
            byarm[key].update(actions=stats["all"]["actions"],chars=stats["all"]["chars"])
        for k in qids:
            row=answers[key,k]
            if not task:
                hits=[dict(ref="S"+str(i+1),**extract(h)) for i,h in enumerate(raw[k]["hits"])]
                selected=scores[k]
                detail=dict(full=selected["evidence_complete"],docs=selected["doc_top5_all"],
                             count=selected["evidence_groups"],needs=selected["groups"],chars=selected["chars"])
                assigned=read_json(folder/"blind/read"/(row["reader"]+".json"))
                given=indexed(assigned)[k]
                assert given["question"]==questions[k]["question"]
                assert [{f:h[f] for f in ("ref","title","start","end","text")} for h in hits]==given["sources"]
            else:
                hits=row["cited"]
                detail=dict(actions=row["actions"],chars=row["chars"])
            detail.update(answer=row["answer"],refs=row["refs"],passed=row["passed"],split=row["split"],
                         hits=hits,missing=row["unavailable"],
                         grades=[{field:x[field] for field in ("complete","supported","overclaim","abstained","reason")}
                                   for x in row["grades"].values()])
            if key in {"vaks_words","vaks_plan","bm25_words","auto","matched","reading","aided","brief"}:
                detail["terms"]=auto_terms[k]["terms"]
            rows[k]["results"][key]=detail
    return dict(arms=byarm,rows=list(rows.values()),note=NOTES[version-1],version=version,
                label=["首轮原问","自动译词","按段细读","自主补查","首篇试验"][version-1],
                comparisons={k:v["all"] for k,v in a["comparisons"].items()},
                agreement=a["agreement"],desk=task)


def build(n):
    docs=source_lines()
    trials=[build_trial(i,docs) for i in range(1,n+1)]
    life=read_json(ROOT/"results/life_demo.json")
    choice=read_json(ROOT/"results/trial-v3/decision.json") if n>=3 else {}
    obj=dict(trials=trials,life=[{k:t.get(k) for k in ("case","kind","at","question","answer","passed","expected","actual")}
                                for t in life["cases"]],choice=choice)
    raw=json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<",r"\u003c")
    template=(ROOT/"tools/report.html").read_text()
    html=template.replace("<!--TRIALS-->",raw)
    dest=ROOT/("验收台.html" if n==5 else "results/followup/验收预览.html")
    atomic_write(dest,html.encode("utf-8"))
    print(dest,len(html.encode("utf-8")),sum(len(t["rows"])*len(t["arms"]) for t in trials))

if __name__=="__main__":
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument("--rounds",choices=[2,3,4,5],type=int,default=5)
    build(parser.parse_args().rounds)
