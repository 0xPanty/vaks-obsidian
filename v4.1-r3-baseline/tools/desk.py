"""Local, capped researcher exercise. Keep the text actually returned by every action."""
import argparse
from collections import defaultdict
from functools import lru_cache
import json, os, random, re, sys
from study import blind
from study.seal import checksums
from study.score import indexed, source_lines, paired
from vaks.common import ROOT, read_json, span, digest, utc

HOME=ROOT/"results/desk"
TEST=ROOT/"study/round3/sealed"
AUTO=ROOT/"results/trial-v3/auto.json"
ARMS=("direct","aided")
CAP=6000

@lru_cache(maxsize=1)
def library():
    docs=source_lines()
    return {f"D{i:03d}":(d,*docs[d]) for i,d in enumerate(docs,1)}

def block(doc,start,end):
    key,meta,lines=library()[doc]
    return dict(doc=doc,doc_id=key,title=meta["title"],path=meta["relative_path"],start=start,end=end,
                text=span(lines,start,end))

def display(hits):
    prev=None
    result=[]
    for h in hits:
        d=h["doc"]
        if prev!=d:
            result.append(d+"  "+h["path"])
        prev=d
        if "start" in h:
            result.extend(f'{d} L{i}  {text}' for i,text in enumerate(h["text"].split("\n"),h["start"]))
    return "\n".join(result)

def action(items):
    hits=[]
    chars=0
    more=False
    for h in items:
        size=len(h["text"]) if "start" in h else len(h["path"])
        if hits and (chars+size>CAP or len(hits)>=150 or len(display(hits+[h]))>9600):
            more=True
            break
        hits.append(h)
        chars+=size
    return dict(chars=chars,more=more,hits=hits)

def navigate(args):
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=["files","read","find"])
    parser.add_argument("needle")
    parser.add_argument("start",type=int,nargs="?",default=1)
    parser.add_argument("end",type=int,nargs="?")
    parser.add_argument("--all",action="store_true")
    parser.add_argument("--path",default="")
    parser.add_argument("--skip",type=int,default=0)
    opt=parser.parse_args(args)
    terms=[v.casefold() for v in opt.needle.split("|") if v]
    def matches(text):
        lowered=text.casefold()
        return (all if opt.all else any)(t in lowered for t in terms)
    if opt.mode=="read":
        d=opt.needle.upper()
        if d not in library():
            raise ValueError("unknown file")
        n=len(library()[d][2])
        for line in range(max(1,opt.start),min(opt.end or n,n)+1):
            yield block(d,line,line)
        return
    skip=opt.skip
    for doc,(key,meta,lines) in library().items():
        path=meta["relative_path"]
        if opt.path.casefold() not in (doc+" "+path).casefold():
            continue
        if opt.mode=="files":
            if matches(doc+" "+path):
                if skip>0:
                    skip-=1
                else:
                    yield dict(doc=doc,path=path)
            continue
        for line,text in enumerate(lines,1):
            if matches(text):
                if skip>0:
                    skip-=1
                else:
                    yield block(doc,line,line)

def initial(item):
    alias={v[0]:d for d,v in library().items()}
    hits=[]
    for h in item["hits"]:
        obj=block(alias[h["doc_id"]],h["start"],h["end"])
        assert obj["text"]==h["text"]
        hits.append(obj)
    return action(hits)

def distribute():
    rng=random.Random(44032)
    q=indexed(read_json(TEST/"queries.json"))
    g=indexed(read_json(TEST/"gold.json"))
    auto=indexed(read_json(AUTO))
    keys=sum(([k for k in sorted(q) if g[k]["category"]==c][:4] for c in
              ["transcript","bilingual","bounded_gap"]),[])
    assert len(keys)==12
    first=keys[:]
    rng.shuffle(first)
    second=first[rng.randrange(1,len(keys)):]
    second+=first[:len(keys)-len(second)]
    HOME.mkdir(mode=0o700,exist_ok=False)
    for sub in ("judge","grades","key"):
        (HOME/sub).mkdir(mode=0o700)
    assignments={}
    for i,(direct,aided) in enumerate(zip(first,second),1):
        w=f"W{i:02d}"
        packet=[]
        dest=HOME/w
        dest.mkdir(mode=0o700)
        assignments[w]={direct:"direct",aided:"aided"}
        for k,arm in assignments[w].items():
            obj=dict(**q[k],remaining=6)
            if arm=="aided":
                a=initial(auto[k])
                obj.update(remaining=5,initial=display(a["hits"]),more=a["more"])
                blind.immutable(dest/(k+"-01.json"),dict(args=["auto"],**a))
            packet.append(obj)
        rng.shuffle(packet)
        blind.immutable(dest/"input.json",packet)
    marked=[TEST/"queries.json",TEST/"gold.json",AUTO,ROOT/"tools/desk.py",ROOT/"study/DESK.md",
            ROOT/"study/DESK_READER.md",*HOME.glob("W*/*.json")]
    blind.immutable(HOME/"key/readers.json",dict(assignments=assignments,sha256=checksums(marked),created=utc()))
    print("assigned",len(assignments),"readers")

def reader(w):
    key=read_json(HOME/"key/readers.json")
    if w not in key["assignments"]:
        raise ValueError("unknown reader")
    for p,h in key["sha256"].items():
        if digest((ROOT/p).read_bytes())!=h:
            raise ValueError("changed initial packet or tool")
    return key["assignments"][w]

def ask(w,k,*args):
    if any((HOME/"judge").glob("*.json")):
        raise ValueError("answers already submitted for review")
    if k not in reader(w):
        raise ValueError("only your own question")
    d=HOME/w
    step=len(list(d.glob(k+"-*.json")))+1
    if step>6:
        raise ValueError("no actions left")
    a=action(navigate(args))
    with (d/f"{k}-{step:02d}.json").open("x") as f:
        json.dump(dict(args=args,**a),f,ensure_ascii=False,indent=1)
    print(display(a["hits"]) or "没有符合条件的内容")
    print(k,"剩余",6-step,"次", "尚有更多内容" if a["more"] else "")

def validate(w):
    d=HOME/w
    assigned=reader(w)
    answers=indexed(read_json(d/"answers.json"))
    if answers.keys()!=assigned.keys():
        raise ValueError("incorrect questions")
    rows=[]
    for k,arm in assigned.items():
        a=answers[k]
        if (set(a)!={"id","answer","refs"} or not isinstance(a["answer"],str) or
            not 1<=len(a["answer"].strip())<=900 or not isinstance(a["refs"],list) or len(a["refs"])>8):
            raise ValueError("incorrect format "+k)
        actions=sorted(d.glob(k+"-*.json"))
        chars=0
        viewed=defaultdict(set)
        assert len(actions)<=6
        for i,p in enumerate(actions,1):
            assert p.name==f"{k}-{i:02d}.json"
            obj=read_json(p)
            args=obj.pop("args")
            if not (arm=="aided" and i==1):
                assert obj==action(navigate(args)),"action replay mismatch"
            chars+=obj["chars"]
            for h in obj["hits"]:
                if "start" in h:
                    viewed[h["doc"]].update(range(h["start"],h["end"]+1))
        cited=[]
        for num,ref in enumerate(a["refs"],1):
            doc,s,e=ref["doc"],ref["start"],ref["end"]
            if (type(s) is not int or type(e) is not int or not 1<=s<=e or
                 e>len(library()[doc][2]) or not set(range(s,e+1))<=viewed[doc]):
                raise ValueError(f"{k} ref {num} not fully displayed")
            hit=block(doc,s,e)
            if not hit["text"].strip():
                raise ValueError("empty quote")
            cited.append(dict(ref=str(num),**{x:hit[x] for x in ("title","start","end","text")}))
        refs=[h["ref"] for h in cited]
        missing=[r for r in re.findall(r"\[(\d+)\]",a["answer"]) if r not in refs]
        if missing:
            raise ValueError(f"{k} unknown citation {missing}")
        rows.append(dict(id=k,reader=w,arm=arm,answer=a["answer"],refs=refs,cited=cited,unavailable=[],
                         actions=len(actions),chars=chars))
    return rows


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
        rng=random.Random(7714+i)
        order=sorted(data)
        rng.shuffle(order)
        key={}
        packet=[]
        swap=([True,False]*6)
        rng.shuffle(swap)
        for k,flip in zip(order,swap):
            arms=ARMS[::-1] if flip else ARMS
            responses=[]
            key[k]={}
            for label,arm in zip("AB",arms):
                row=data[k][arm]
                key[k][label]=dict(arm=arm,reader=row["reader"])
                responses.append(dict(label=label,**{z:row[z] for z in ("answer","refs","cited","unavailable")}))
            packet.append(dict(id=k,question=q[k]["question"],expected=g[k]["expected"],constraints=g[k]["constraints"],
                 reference_groups=[[excerpt(e) for e in group] for group in g[k]["evidence_groups"]],responses=responses))
        path=HOME/"judge"/name
        blind.immutable(path,packet)
        blind.immutable(HOME/"key"/name,dict(assignments=key,sha256=checksums([path,*HOME.glob("W*/*.json")])))
        print(name,len(packet)*2)

def combine():
    blind.HOME=HOME
    g=indexed(read_json(TEST/"gold.json"))
    grades=defaultdict(dict)
    for suffix in "ab":
        name="J01"+suffix
        blind.validate(name)
        assert checksums([HOME/"judge"/(name+".json"),*HOME.glob("W*/*.json")])==read_json(HOME/"key"/(name+".json"))["sha256"]
        key=read_json(HOME/"key"/(name+".json"))["assignments"]
        for obj in read_json(HOME/"grades"/(name+".json")):
            k=obj["id"]
            grades[k,key[k][obj["label"]]["arm"]][suffix]=obj
    items=[]
    for w in read_json(HOME/"key/readers.json")["assignments"]:
        for row in validate(w):
            k,arm=row["id"],row["arm"]
            checks=grades[k,arm]
            def accept(o):
                return bool(row["refs"] and o["complete"] and o["supported"] and not o["overclaim"] and not o["abstained"])
            a,b=accept(checks["a"]),accept(checks["b"])
            items.append(dict(**row,grades=checks,category=g[k]["category"],scored=g[k]["score_retrieval"],
                              passed=a and b,panel_a=a,panel_b=b,split=a!=b))
    def tally(rows):
        return dict(n=len(rows),**{z:sum(r[z] for r in rows) for z in ("passed","chars","actions","split")})
    summary={}
    for arm in ARMS:
        rows=[r for r in items if r["arm"]==arm]
        summary[arm]=dict(all=tally(rows),answerable=tally([r for r in rows if r["scored"]]),
                          gap=tally([r for r in rows if not r["scored"]]))
    compare=paired(*[{r["id"]:r["passed"] for r in items if r["arm"]==a} for a in ARMS])
    result=dict(summary=summary,items=items,agreement=blind.agreement(items),comparisons={"direct__aided":{"all":compare}},
                hashes=checksums(HOME.glob("*/*.json")))
    blind.immutable(HOME/"answers.json",result)
    print(summary,compare)

if __name__=="__main__":
    os.umask(0o077)
    task,*args=sys.argv[1:]
    if task=="ask":
        ask(*args)
    elif task=="validate":
        print("OK",len(validate(*args)))
    elif task in ("distribute","review","combine"):
        globals()[task]()
    else:
        raise ValueError("unknown task")

