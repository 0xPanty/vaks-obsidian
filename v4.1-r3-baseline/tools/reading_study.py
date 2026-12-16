"""Developer-only within-document experiment on opened material. First search files/ranks are fixed."""
from collections import defaultdict
import os
import sys
from pathlib import Path
import time
from dataclasses import replace
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from vaks.common import read_json,write_json,canonical,digest
from vaks.search import Engine,Tuning,Request
from vaks.matching import eligible
from study.score import indexed,source_lines,score,paired
from vaks.selection import Selector

TRIALS={"control":(0,0,0),"near":(0,0,1.4),"edge":(0,.14,0),"soft":(.55,0,0),
        "focus":(1.5,0,0),"join":(1.5,.12,.85),"flex":(.55,.12,.85),
        "bound":(0,.19,1.5),"high":(4,.17,.55),"read":(1,.07,1.7)}
def main(name):
    os.umask(0o077)
    dest=ROOT/"results/followup"/name
    dest.mkdir(exist_ok=False)
    engine=Engine.load(semantic="required")
    selector=engine.selector
    docs=source_lines()
    cfg=read_json(ROOT/"settings.json")
    original=selector.choose
    intercept={}
    def analyze(note,plan,idf,local,marked,**kw):
        standard=original(note,plan,idf,local,marked,**kw)
        if plan.request.automatic_terms:
            for key,options in TRIALS.items():
                if key=="control":continue
                intercept[key,note.doc_id]=original(note,plan,idf,local,marked,reading=options)
        return standard
    selector.choose=analyze
    datasets={"dev":ROOT/"study/dev","first":ROOT/"study/unseen","second":ROOT/"study/round2/sealed"}
    summary={}
    for split,d in datasets.items():
        qs=read_json(d/"queries.json")
        if split=="dev":
            tr={q["id"]:q["terms"] if eligible(q["question"]) else "" for q in read_json(ROOT/"results/followup/mt-dev/terms.json")}
        else:
            origin=ROOT/"results"/("trial-v2" if split=="second" else "followup/actual")
            tr={q["id"]:q["terms"] for q in read_json(origin/"auto.words.json")}
            previous=indexed(read_json(origin/"auto.json"))
        arms=defaultdict(list)
        for n,q in enumerate(qs):
            ident=q["id"]
            req=Request(q["question"],automatic_terms=tr[ident],use_memory=False)
            intercept.clear()
            found=engine.search(req,options=Tuning(**cfg["fast" if tr[ident] else "raw"]))
            hits=found["hits"]
            if split!="dev":
                coords=lambda row:[(h["doc_id"],h["start"],h["end"]) for h in row]
                if coords(hits)!=coords(previous[ident]["hits"]):
                    raise ValueError("baseline mismatch "+ident)
            for key in TRIALS:
                seen=set()
                result=[]
                for h in hits:
                    doc=h["doc_id"]
                    alt=intercept.get((key,doc))
                    if not alt:
                        result.append(h)
                    elif doc not in seen:
                        result.extend(engine.snapshot.notes[doc].hit(i+1,j) for i,j,_ in alt)
                    seen.add(doc)
                arms[key].append(dict(id=ident,hits=result))
        gold=read_json(d/"gold.json")
        summary[split]={}
        for key,data in arms.items():
            metrics=score(gold,data,docs)
            rows={r["id"]:r["evidence_complete"] for r in metrics["per_query"] if r["score_retrieval"]}
            if key=="control":control=rows
            stats=paired(control,rows)
            categories={k:v["evidence_complete"] for k,v in metrics["by_category"].items()}
            summary[split][key]=dict(opt=TRIALS[key],categories=categories,stats=stats)
            print(split,key,stats["right"],len(stats["right_only"]),len(stats["left_only"]),list(categories.values()),flush=True)
            write_json(dest/(split+"-"+key+".json"),metrics)
        write_json(dest/"summary.json",summary)

if __name__=="__main__":
    main(sys.argv[1])

