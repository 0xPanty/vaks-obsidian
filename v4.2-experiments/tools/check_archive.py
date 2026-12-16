"""Run the same two-transfer exercise with verified archived evidence."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,os,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
if "--staging" in sys.argv:
    sys.path.insert(0,str(ROOT/"experiments/port-next"))
import vaks
from tools.continuity_probe import experiment,repeated_marks
from vaks.common import write_json,digest

def run():
    order=("clean","rename","unsynced","edit","removed","replaced","stale_retraction",
           "mark_only","expired_mark","revoked_mark","mixed_mark","move_edit","stable_move_edit")
    summary={}
    with TemporaryDirectory() as tmp:
        for c in order:
            result=experiment(Path(tmp)/c,c,dict(include_history=True))
            summary[c]=result
            trials=result.get("rounds",[])
            if c=="unsynced":
                good=result.get("stop")=="backup" and result.get("rollback")
            else:
                good=(len(trials)==2 and all(r["same_exports_and_answers"] and r["same_status"] and
                     r["same_summary"] and r["schema"]=="portable.2" for r in trials))
            print(c,good,result.get("reason",""),flush=True)
            assert good,c
        marks=repeated_marks(Path(tmp)/"marks")
        print(marks)
        assert all(r["last_recalled"] for r in marks)
    directory=Path(vaks.__file__).parent
    name="staged" if "--staging" in sys.argv else "history"
    report=dict(modules={p.name:digest(p.read_bytes()) for p in directory.glob("*.py")},
                cases=summary,repeated=marks,synthetic=True)
    write_json(ROOT/"results/followup/continuity"/(name+".json"),report)


if __name__=="__main__":
    os.umask(0o077)
    run()
