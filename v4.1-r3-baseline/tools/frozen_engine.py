"""Fresh-process adapter. Import only the sealed Python sources, use the shared frozen data."""
from pathlib import Path
import argparse
import os
import sys
import hashlib
import json

ROOT=Path(__file__).resolve().parents[1]
OLD=ROOT/"artifacts/trial-v1"
PIN="92db34ec633a69be3987a99b94335aebf5feb5fe073b6728d02371038c790fdb"

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def run(src,dest,name):
    if sha(OLD/"seal.json")!=PIN:
        raise ValueError("version pin")
    meta=json.loads((OLD/"seal.json").read_bytes())
    if any(sha(OLD/k)!=v for k,v in meta["sha256"].items()):
        raise ValueError("archive drift")
    if meta["corpus"]!=sha(ROOT/"data/snapshot/manifest.json"):
        raise ValueError("corpus drift")
    if "vaks" in sys.modules or "study" in sys.modules:
        raise RuntimeError("launch in a new Python process")
    sys.path.insert(0,str(OLD))
    import vaks.common as common
    common.ROOT=ROOT
    common.DEFAULT_RUN=ROOT/"run"
    common.DEFAULT_DATA=ROOT/"data/snapshot"
    from study.run import execute,Tuning
    execute(src,{name:Tuning(**common.read_json(OLD/"settings.json")["raw"])},dest)
    for key,mod in sys.modules.copy().items():
        if key.split(".")[0] in {"study","vaks"}:
            if not Path(mod.__file__).resolve().is_relative_to(OLD):
                raise RuntimeError("unexpected dependency "+key)
    if src.resolve()==(ROOT/"study/unseen/queries.json").resolve():
        def coords(results):
            return {r["id"]:[(h["doc_id"],h["start"],h["end"]) for h in r["hits"]]
                    for r in common.read_json(results)}
        if coords(dest/(name+".json"))!=coords(ROOT/"results/trial-v1/vaks.json"):
            raise ValueError("replay mismatch")
        print("48/48 identical ordered locations")
    print("source archive verified",PIN)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("queries",type=Path)
    p.add_argument("dest",type=Path)
    p.add_argument("name")
    args=p.parse_args()
    run(args.queries,args.dest,args.name)
