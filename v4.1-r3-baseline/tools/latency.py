"""Replay all third-round questions after choosing settings. Local desktop use, no feedback."""
import os,statistics,time,math
from pathlib import Path
from vaks.common import ROOT,DEFAULT_RUN,read_json,write_json,digest,utc
from vaks.workspace import Workspace
from study.score import indexed,source_lines,score
from study.seal import checksums

SRC=ROOT/"results/trial-v3"
Q=ROOT/"study/round3/sealed"
DEST=ROOT/"results/release/replay"
def signature(row):
    return [[h[f] for f in ("doc_id","start","end","text")] for h in row["hits"]]

def main():
    if (DEFAULT_RUN/"personal.sqlite").exists():
        raise ValueError("Need unmarked copy.")
    questions=read_json(Q/"queries.json")
    gold=read_json(Q/"gold.json")
    docs=source_lines()
    mode="reading" if read_json(SRC/"decision.json")["promote"] else "auto"
    DEST.mkdir(mode=0o700)
    paths=[*sorted((ROOT/"vaks").glob("*.py")),ROOT/"settings.json",Path(__file__).resolve(),Q/"queries.json",
           Q/"gold.json",SRC/(mode+".json"),SRC/"bm25.json"]
    selected={key for w in read_json(ROOT/"results/trim/key/readers.json")["assignments"].values() for key in w}
    assert len(selected)==12
    result=dict(start=utc(),method=mode,sha256=checksums(paths),checks={})
    for method in ("bm25","fast","vaks"):
        start=time.perf_counter()
        reference=indexed(read_json(SRC/(("bm25" if method=="bm25" else mode)+".json"))) if method!="fast" else {}
        stats=result["checks"][method]={}
        with Workspace.open(semantic="required") as ws:
            stats["workspace_load_s"]=round(time.perf_counter()-start,3)
            first={}
            for title in ["new","repeat"]:
                durations=[]
                rows=[]
                checks=[]
                for i,q in enumerate(questions):
                    start=time.perf_counter()
                    packet=ws.invoke("search",dict(question=q["question"],method=method,use_memory=False))
                    dt=round(1000*(time.perf_counter()-start),3)
                    k=q["id"]
                    row=dict(id=k,hits=packet["hits"])
                    sig=signature(row)
                    if title=="new":
                        first[k]=sig
                    rec=packet["diagnostics"]["assistance"]
                    checks.append(dict(id=k,ms=dt,same_as_first=first[k]==sig,translation_cached=rec["cached"],
                                       auto_terms=rec["source"]=="local",translation_ms=rec["elapsed_ms"],
                                       matches_pin=(signature(reference[k])==sig if k in reference else None)))
                    durations.append(dt)
                    rows.append(row)
                metrics=score(gold,rows,docs)
                stats[title]=summary=dict(n=len(rows),first_ms=durations[0],median_ms=round(statistics.median(durations),2),
                        p95_ms=sorted(durations)[math.ceil(len(rows)*.95)-1],translated=sum(v["auto_terms"] for v in checks),
                        reused=sum(v["translation_cached"] for v in checks),repeat_mismatch=[v["id"] for v in checks if not v["same_as_first"]],
                        pin_mismatch=[v["id"] for v in checks if v["matches_pin"] is False],
                        full=metrics["summary"]["evidence_complete"])
                print(method,title,summary,flush=True)
                write_json(DEST/f"{method}-{title}.json",dict(times=checks,score=metrics,
                    excerpts={x["id"]:digest(str(signature(x))) for x in rows}))
            if method=="vaks":
                partial={}
                for q in questions:
                    k=q["id"]
                    if k not in selected:
                        continue
                    response=ws.invoke("search",dict(question=q["question"],method=method,use_memory=False,brief=True))
                    ranked=list(dict.fromkeys(h["doc_id"] for h in reference[k]["hits"]))
                    partial[k]=dict(brief=response["brief_applied"],matches_first=signature(response)==[r for r in first[k] if r[0]==ranked[0]],
                        matches_navigation=[d["doc_id"] for d in response["next_documents"]]==ranked[1:],
                        notice=response["brief_notice"])
                result["brief"]=partial
    assert checksums(paths)==result["sha256"]
    result["finished"]=utc()
    write_json(DEST/"summary.json",result)
    if any(phase["repeat_mismatch"] or phase["pin_mismatch"] for entry in result["checks"].values()
           for phase in [entry["new"],entry["repeat"]]):
        raise ValueError("A result differed; inspect before claiming reproduction.")

if __name__=="__main__":
    os.umask(0o077)
    main()
