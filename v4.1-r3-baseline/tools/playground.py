"""Demonstrate the real engine on disposable, fictional documents. No sample or personal record touched."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import os
from vaks.indexing import index
from vaks.workspace import Workspace,state
from vaks.webapp import serve

SPACE="社团演练"
QUESTIONS=[
    ("更正压过旧标记","天文社星灯之夜的集合地点在哪里？"),
    ("同名活动","星灯之夜的集合地点在哪里？"),
    ("核对例外","观星预约需要带什么，志愿者也一样吗？"),
]
DOCS={
 "first":("01 最初通知","天文社星灯之夜的集合地点为北观星台。"),
 "change":("02 场地更正","天文社星灯之夜的集合地点改为南草坪。新安排从 2024 年 3 月 1 日生效。"),
 "other":("03 戏剧社通知","戏剧社星灯之夜的集合地点为三号排练厅。"),
 "guide":("04 观星预约须知","观星预约成功后，入场请带预约回执和学生证。\n志愿者可免预约回执，仍须带学生证及值班证。"),
 "extra":("05 天文社最新公告","天文社星灯之夜的集合地点正式更正为西穹顶。"),
}
GUIDE=dict(questions=QUESTIONS,subject="天文社星灯之夜",field="集合地点",before="2024-03-15",
           known="2024-03-20",after="2024-04-03")
def prepare(base):
    root=base/"notes"
    run=base/"run"
    root.mkdir()
    for d,(title,text) in DOCS.items():
        (root/(title+".md")).write_text(f"---\nvaks_id: {d}\nkind: original\n---\n{text}\n")
    index(root,run,space=SPACE,frozen=False)
    with Workspace.open(run,semantic="off",read_only=False) as w:
        def event(d,name,value,start,known,prior=()):
            return dict(id=d,domain=SPACE,subject=name,aliases=["星灯之夜"],field="集合地点",
                        status="confirmed",role="original",value=value,valid_from=start,recorded_at=known,
                        supersedes=list(prior),anchors=[w.snapshot.notes[d].anchor(5,5)])
        with state(run,w.snapshot,write=True) as (feedback,ledger):
            a=event("first",GUIDE["subject"],"北观星台","2024-02-01","2024-02-01")
            ledger.add([a,event("other","戏剧社星灯之夜","三号排练厅","2024-02-08","2024-02-08")])
            feedback.remember(QUESTIONS[0][1],a["anchors"],domain=SPACE,confirmed=True,ttl_days=30)
            ledger.add([event("change",GUIDE["subject"],"南草坪","2024-03-01","2024-04-02",["first"])])
    return run

def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser()
    ap.add_argument("--no-browser",action="store_true")
    ap.add_argument("--idle",type=int,default=1800)
    args=ap.parse_args()
    with TemporaryDirectory(prefix="vaks-lesson-") as tmp:
        run=prepare(Path(tmp).resolve())
        print("演练只用虚构笔记。正常退出会清除演练资料，主动下载的摘录请自行保管。",flush=True)
        serve(run,not args.no_browser,args.idle,lesson=GUIDE)
    print("演练临时目录已移除。",flush=True)
if __name__=="__main__":
    main()
