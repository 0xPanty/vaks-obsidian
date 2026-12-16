"""Second-trial auto as an independent third-trial control."""
from pathlib import Path
import sys
import hashlib
import json

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"artifacts/trial-v2"
PIN="6eb8138b4b18aa48a9641f1396cef11f0efb8418463be437a0fa31e2824049ec"


def sh(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def main(questions,dest):
    if sh(SRC/"seal.json")!=PIN:
        raise ValueError("unexpected archive")
    seal=json.loads((SRC/"seal.json").read_bytes())
    if any(sh(SRC/k)!=v for k,v in seal["sha256"].items()):
        raise ValueError("modified code archive")
    if any(sh(ROOT/k)!=v for k,v in seal["pins"].items()):
        raise ValueError("pin mismatch")
    if "vaks" in sys.modules or "study" in sys.modules:
        raise ValueError("need a fresh Python process")
    sys.path.insert(0,str(SRC))
    import vaks.common as c
    c.ROOT=ROOT
    c.DEFAULT_RUN=ROOT/"run"
    c.DEFAULT_DATA=ROOT/"data/snapshot"
    old=c.read_json(SRC/"settings.json")
    new=c.read_json(ROOT/"settings.json")
    if any(new[k]!=old[k] for k in ("raw","fast","planned","deep")):
        raise ValueError("ranking parameters changed")
    from study.retest import worker
    worker("auto",questions,dest)
    for key,mod in sys.modules.copy().items():
        if key.split(".")[0] in {"study","vaks"} and not Path(mod.__file__).resolve().is_relative_to(SRC):
            raise RuntimeError("unexpected module "+key)
    print("verified",PIN)


if __name__=="__main__":
    import os
    os.umask(0o077)
    main(*map(Path,sys.argv[1:]))
