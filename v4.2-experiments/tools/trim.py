"""Choice of first page, fixed retrieval and review inputs. All subsequent actions use desk.py."""
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
import os
import random
import sys
from unittest.mock import patch
from study import blind
from study.seal import checksums
from study.score import indexed,paired
from tools import desk
from tools.desk import ROOT,AUTO,TEST,display,initial,block,action,library,read_json,utc

HOME=ROOT/"results/trim"
ARMS=("direct","aided","brief")
FULL=desk.navigate
ASSIGNMENT=desk.reader

@lru_cache(maxsize=1)
def candidates():
    return indexed(read_json(AUTO))

def selected(k):
    hits=initial(candidates()[k])["hits"]
    first=hits[0]["doc_id"]
    shown=[]
    paths={}
    for h in hits:
        if h["doc_id"]==first:
            shown.append(h)
        else:
            paths[h["doc"]]=h["path"]
    return action(shown+[dict(doc=d,path=p) for d,p in paths.items()])

def distribute():
    rng=random.Random(705198)
    q=indexed(read_json(TEST/"queries.json"))
    g=indexed(read_json(TEST/"gold.json"))
    used={r["id"] for r in read_json(ROOT/"results/desk/answers.json")["items"]}
    ids=sorted(k for k in g if k not in used and g[k]["category"] in ("bilingual","transcript","multi"))
    assert len(ids)==12 and len(used)==12
    rng.shuffle(ids)
    HOME.mkdir(mode=0o700)
    for sub in ("judge","grades","key"):
        (HOME/sub).mkdir(mode=0o700)
    order=[(k,arm) for arm in ARMS for k in ids]
    while True:
        rng.shuffle(order)
        if all(k!=j and a!=b for (k,a),(j,b) in zip(order[::2],order[1::2])):
            break
    assigned={}
    for i in range(18):
        w=f"W{i+1:02d}"
        packet=[]
        dest=HOME/w
        dest.mkdir(mode=0o700)
        assigned[w]=dict(order[2*i:2*i+2])
        for k,arm in assigned[w].items():
            obj=dict(**q[k],remaining=6)
            if arm!="direct":
                a=selected(k) if arm=="brief" else initial(candidates()[k])
                obj.update(remaining=5,initial=display([h for h in a["hits"] if "start" in h]),more=a["more"])
                if arm=="brief":
                    obj["其他候选文件"]=display([h for h in a["hits"] if "start" not in h])
                blind.immutable(dest/(k+"-01.json"),dict(args=[arm],**a))
            packet.append(obj)
        blind.immutable(dest/"input.json",packet)
    locked=[TEST/"queries.json",TEST/"gold.json",AUTO,ROOT/"tools/desk.py",ROOT/"tools/trim.py",
        ROOT/"study/SMALL.md",ROOT/"study/SMALL_READER.md",ROOT/"results/desk/answers.json",*HOME.glob("W*/*.json")]
    blind.immutable(HOME/"key/readers.json",dict(assignments=assigned,sha256=checksums(locked),created=utc()))
    print("assigned",len(assigned),"readers")

def navigate(args):
    if args[0]=="more" and len(args)==2:
        yield from initial(candidates()[args[1]])["hits"]
    else:
        yield from FULL(args)

def ask(w,k,*args):
    if args and args[0]=="more":
        if len(args)!=1 or desk.reader(w)[k]!="brief":
            raise ValueError("仅适用于有其他候选文件的题目")
        args=("more",k)
    with patch.object(desk,"navigate",navigate):
        desk.ask(w,k,*args)

def validate(w):
    original=ASSIGNMENT(w)
    for k,arm in original.items():
        actions=sorted((HOME/w).glob(k+"-*.json"))
        if arm!="direct":
            initial_log=read_json(actions[0])
            a=selected(k) if arm=="brief" else initial(candidates()[k])
            assert initial_log==dict(args=[arm],**a)
        for path in actions:
            args=read_json(path)["args"]
            if args[0]=="more":
                assert arm=="brief" and args==["more",k]
    def role(_):
        return {k:("aided" if arm=="brief" else arm) for k,arm in original.items()}
    with patch.object(desk,"reader",role),patch.object(desk,"navigate",navigate):
        out=desk.validate(w)
    for record in out:
        record["arm"]=original[record["id"]]
    return out

def review():
    q=indexed(read_json(TEST/"queries.json"))
    g=indexed(read_json(TEST/"gold.json"))
    data=defaultdict(dict)
    for w in read_json(HOME/"key/readers.json")["assignments"]:
        for row in validate(w):
            data[row["id"]][row["arm"]]=row
    assert len(data)==12 and all(set(u)==set(ARMS) for u in data.values())
    alias={entry[0]:k for k,entry in library().items()}
    def excerpt(ref):
        v=block(alias[ref["doc_id"]],ref["start"],ref["end"])
        return {k:v[k] for k in ("title","start","end","text")}
    for i,suffix in enumerate("ab"):
        name=f"J01{suffix}.json"
        rng=random.Random(47149+i)
        order=sorted(data)
        rng.shuffle(order)
        key={}
        packet=[]
        for index,k in enumerate(order):
            if index%3==0:
                arms=list(ARMS)
                rng.shuffle(arms)
            arms=arms[1:]+arms[:1]
            responses=[]
            key[k]={}
            for label,arm in zip("ABC",arms):
                row=data[k][arm]
                key[k][label]=dict(arm=arm,reader=row["reader"])
                responses.append(dict(label=label,**{z:row[z] for z in ("answer","refs","cited","unavailable")}))
            packet.append(dict(id=k,question=q[k]["question"],expected=g[k]["expected"],constraints=g[k]["constraints"],
                 reference_groups=[[excerpt(e) for e in group] for group in g[k]["evidence_groups"]],responses=responses))
        path=HOME/"judge"/name
        blind.immutable(path,packet)
        blind.immutable(HOME/"key"/name,dict(assignments=key,sha256=checksums([path,*HOME.glob("W*/*.json")])))
        print(name,len(packet)*3)

def combine():
    original=blind.immutable
    def extra(path,result):
        items=result["items"]
        for a,b in combinations(ARMS,2):
            compare=paired(*[{r["id"]:r["passed"] for r in items if r["arm"]==x} for x in (a,b)])
            result["comparisons"][a+"__"+b]={"all":compare}
        original(path,result)
    with patch.object(desk,"ARMS",ARMS),patch.object(desk,"validate",validate),patch.object(blind,"immutable",extra):
        desk.combine()

def execute(task,*args):
    os.umask(0o077)
    with patch.object(desk,"HOME",HOME):
        if task=="validate":
            print("OK",len(validate(*args)))
        elif task in {"ask","distribute","review","combine"}:
            globals()[task](*args)
        else:
            raise ValueError(task)
if __name__=="__main__":
    execute(*sys.argv[1:])
