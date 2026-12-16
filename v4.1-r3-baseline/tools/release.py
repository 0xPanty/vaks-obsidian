"""Local source checkpoint and reproducibility audit. No personal records or raw notes in the code copy."""
import argparse
import hashlib
import os
import shutil
from unittest.mock import patch
from study import blind,blind2,confirm
from study.control import check_files
from study.score import score,source_lines
from study.seal import checksums
from tools import desk,trim,trim_score
from vaks.common import ROOT,DEFAULT_DATA,read_json,write_json,utc

REL=ROOT/"artifacts/release"
INPUTS=["study/unseen","study/round2/sealed","study/round3/sealed"]
OUT=ROOT/"results/release"
def sha(p):
    if not p.is_file() or p.is_symlink():
        raise ValueError("expected regular file "+str(p))
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def verify_set(folder,hashes):
    for rel,expected in hashes.items():
        path=folder/rel
        if not path.resolve().is_relative_to(folder) or sha(path)!=expected:
            raise ValueError("hash mismatch "+str(path))
    return len(hashes)

def check_saved(path,obj):
    if read_json(path)!=obj:
        raise ValueError("archived results differ "+str(path))

def source_files():
    paths=set()
    for pattern in ("vaks/*.py","web/*","tests/*.py","study/*.py","study/*.md","study/pilot/**/*.py",
                    "study/pilot-sha.json","tools/*.py","tools/*.html","tools/*.cjs","*.command",
                    "env/minimal.in","env/requirements.txt","models/*/sources.json","settings.json"):
        paths.update(p for p in ROOT.glob(pattern) if p.is_file() and not p.name.startswith("."))
    return sorted(paths)

def pins():
    return [DEFAULT_DATA/"manifest.json",*[ROOT/f"artifacts/trial-v{i}/seal.json" for i in (1,2,3)],
        *[ROOT/f"results/trial-v{i}"/name for i in (1,2,3) for name in ("progress.json","answers.json","paired.json")],
        ROOT/"results/trial-v1/transfer.json",ROOT/"results/trial-v3/decision.json",ROOT/"results/desk/answers.json",ROOT/"results/trim/answers.json",
        *[f for f in (ROOT/"models").glob("*/*") if f.is_file() and not f.name.startswith(".")]]

def files_hash(files):
    return {str(p.relative_to(ROOT)):sha(p) for p in sorted(files)}

def snapshot():
    if REL.exists():
        raise FileExistsError(REL)
    files=source_files()
    info=dict(created=utc(),sha256=files_hash(files),pins=files_hash(pins()))
    REL.mkdir(mode=0o700)
    for path in files:
        to=REL/path.relative_to(ROOT)
        to.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        shutil.copy2(path,to)
    verify_set(REL,info["sha256"])
    verify_set(ROOT,info["sha256"])
    write_json(REL/"seal.json",info)
    print("source checkpoint",len(files),sha(REL/"seal.json"))

def check_source():
    info=read_json(REL/"seal.json")
    if files_hash(source_files())!=info["sha256"]:
        raise ValueError("release source set changed")
    return dict(files=verify_set(REL,info["sha256"]),pins=verify_set(ROOT,info["pins"]),
                created=info["created"],seal=sha(REL/"seal.json"))

def results():
    check_files()
    docs=source_lines()
    output={"markdown":len(docs),"trials":[]}
    assert len(docs)==336
    for n,folder in enumerate(INPUTS,1):
        archive=ROOT/f"artifacts/trial-v{n}"
        record=ROOT/f"results/trial-v{n}"
        seal=read_json(archive/"seal.json")
        progress=read_json(record/"progress.json")
        assert sha(archive/"seal.json")==progress.get("seal",progress.get("seal_sha256"))
        if n==1:
            assert sha(DEFAULT_DATA/"manifest.json")==seal["corpus"]
        source=ROOT/folder
        result=dict(version=n,files=verify_set(archive,seal["sha256"]),pins=verify_set(ROOT,seal.get("pins",{})),
               sources=verify_set(ROOT,read_json(source/"sources.json")["hashes"]),
               outputs=verify_set(ROOT,progress.get("outputs",progress.get("result_files"))))
        tasks=read_json(source/"gold.json")
        for m in progress["order"]:
            expected=read_json(record/(m+".score.json"))
            computed=score(tasks,read_json(record/(m+".json")),docs)
            if any(expected[key]!=val for key,val in computed.items()):
                raise ValueError("recalculated score differs "+m)
        if n==2:
            blind2.setup()
        if n==3:
            confirm.setup()
        with patch.object(blind,"immutable",check_saved):
            for batch in range(1,blind.N//blind.PER_PANEL+1):
                blind.build_review(batch)
            blind.combine()
            if n==3:
                confirm.decision()
        answers=read_json(record/"answers.json")
        result.update(conditions=len(progress["order"]),n=len(tasks),answers=len(answers["items"]),
                      grades=2*len(answers["items"]),signature=sha(archive/"seal.json"))
        output["trials"].append(result)
    with patch.object(blind,"immutable",check_saved):
        desk.review()
        desk.combine()
    extra=read_json(desk.HOME/"answers.json")
    output["desk"]={"n":12,"answers":len(extra["items"]),"grades":len(extra["items"])*2}
    assert output["desk"]["answers"]==24
    output["total_answers"]=sum(t["answers"] for t in output["trials"])+output["desk"]["answers"]
    assert output["total_answers"]==600
    with patch.object(blind,"immutable",check_saved):
        trim.execute("review")
        trim_score.combine()
    output["trim"]=dict(n=12,answers=len(read_json(trim.HOME/"answers.json")["items"]),grades=72)
    output["total_answers"]+=output["trim"]["answers"]
    assert output["total_answers"]==636
    assert read_json(ROOT/"settings.json")["auto_reading"]==read_json(ROOT/"results/trial-v3/decision.json")["promote"]
    return output

def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument("task",choices=["verify","freeze","results","source"])
    opt=parser.parse_args()
    if opt.task=="freeze":
        snapshot()
    elif opt.task=="source":
        print(check_source())
    else:
        report=results()
        if opt.task=="verify":
            report["source"]=check_source()
            for name,directory in (("soak-catalog",ROOT/"artifacts/soak-start"),("final-catalog",REL)):
                state=read_json(ROOT/"results"/name/"status.json")
                verify_set(directory,state["sources"])
                if state["stage"]=="done":
                    assert state["integrity"]=="ok"
                report[name]={k:state.get(k) for k in ("stage","publish","read_transactions","crash_recoveries","restarts","integrity","elapsed_s")}
            verify_set(ROOT,read_json(ROOT/"results/release/replay/summary.json")["sha256"])
            OUT.mkdir(mode=0o700,exist_ok=True)
            write_json(OUT/"audit.json",dict(checked=utc(),**report))
        print(report)
if __name__=="__main__":
    main()
