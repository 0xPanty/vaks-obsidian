"""Public developer replay. Run with python -B -m lab.joint42 in a disposable snapshot."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import sys
from lab.scenario42 import REVIEWER, sandbox
from lab.evidence42 import engine_hash


name, topic = "汐风艺校", "教室预约"
scope = name + "的普通会员"
old = scope + "可免费预约五号教室。"
question = scope + "可免费预约五号教室吗？"
neutral = "其他人另核。"
base = old + neutral
rule = "六号教室和七号教室都收费后，五号教室也照价计费。"
policy = {"policy": name + rule}
explicit = {"policy": scope + "预约六号教室和七号教室都收费后，普通会员预约五号教室也照价计费。"}
a = {"memo": name + "普通会员预约六号教室改为每小时收费。"}
b = {"note": a["memo"].replace("六号", "七号")}
c = {"note": name + "普通会员寄存行李箱须交押金。"}
d = {"memo": name + "办公室清点了备用灯管。"}
five = a["memo"].replace("六号", "五号")
amend = {"base": base + name + rule}

# 每个字典代表一次同步。最后一列指最终是否应当继续暂停原判断。
# 还原版属于程序性保护，禁止仅凭旧版再现就自动恢复。
cases = {
    # 初始额外材料或覆盖项，更新，逐次/最后才签，是否应停
    "prior":          (policy, [a,b], True, True),
    "reverse":        (policy, [b,a], True, True),
    "explicit":       (explicit, [a,b], True, True),
    "queued":         (policy, [a,b], False, True),
    "together":       (policy, [a|b], False, True),
    "cited":          (policy, [a,b], True, True),
    "same_source":    ({"base": base+"\n"+name+rule}, [a,b], True, True),
    "in_exception":   ({"base": old+rule}, [a,b], True, True),
    "between":        ({}, [a,policy,b], True, True),
    "after":          ({}, [a,b,policy], True, True),
    "after_no_name":  ({}, [a,b,{"policy": rule}], True, True),
    "amend":          ({}, [a,b,amend], True, True),
    "replace":        ({}, [a,b,{"base": five+neutral}], True, True),
    "revert":         ({}, [a,b,amend,{"base": base}], True, True),
    "change_notice":  ({}, [a,b,{"memo": name+rule}], True, True),
    "one_cause":      (policy, [a], True, False),
    "unrelated_old":  ({"policy": d["memo"]}, [a,b], True, False),
    "other_rooms":    (policy, [{"memo":a["memo"].replace("六号","八号")},
                                {"note":b["note"].replace("七号","九号")}], True, False),
    "other_work":     (policy, [d,c], True, False),
}
for tag, left, right in (("rooms",a,b), ("storage",a,c), ("office",{"memo":c["note"]},{"note":d["memo"]})):
    cases[tag+"_step"] = ({}, [left,right], True, False)
    cases[tag+"_queue"] = ({}, [left,right], False, False)
    cases[tag+"_joint"] = ({}, [left|right], False, False)


def observe(s, key):
    packet = s.ask(question, subject=name, scope=scope, topic=topic)
    k = packet["knowledge"]
    hits = packet["hits"]
    refs = set(k.get("citations", {}).values())
    linked = any(h["origin"]=="reviewed_evidence" and h["doc_id"]=="base"
                 and h["start"]==4 and h["ref"] in refs and old in h["text"] for h in hits)
    return dict(valid=s.card(key)["valid"], status=k["status"], old=k.get("statement")==old,
                linked=linked, refs=sorted(refs), policy_hits=[(h["origin"],h["ref"]) for h in hits if h["doc_id"]=="policy"],
                authorizes_use=packet["diagnosis"].get("authorizes_use"),
                fact_authority=k.get("fact_authority"))


def review(s, key, now):
    row = s.item(key)
    changes = [v for v in row["changes"] if not v["screened_out"]]
    result = dict(pending=[v["key"] for v in changes], offered="irrelevant" in row["next_actions"],
                  preview=False, signed=False)
    if not now or s.card(key)["valid"]:
        return result
    names = sorted({v["key"].split(":",1)[1] for v in changes if v["signal"]=="named_subject"})
    refs = [dict(doc_id=n,line=4) for n in names]
    args = {"citation": refs[0]} if refs else {}
    if len(refs)>1:
        args["additional_citations"] = refs[1:]
    action = s.action(key,"irrelevant","已逐条查看范围和办事对象，核对新资料涉及的业务。",**args)
    try:
        proposal = s.call("resolve",actions=[action])
        result["preview"] = True
        s.call("resolve",actions=proposal["actions"],token=proposal["token"],reviewer=REVIEWER)
        result["signed"] = True
    except ValueError as exc:
        result["rejection"] = str(exc)
    return result


def run(label):
    original, steps, each, should_hold = cases[label]
    with sandbox(domain="教学") as s:
        for doc, body in original.items():
            s.put(doc,body)
        if "base" not in original:
            s.put("base",base)
        s.sync()
        sources = ("base","policy") if label=="cited" else ("base",)
        key = s.approve(*sources,subject=name,scope=scope,topic=topic,statement=old,aliases=[],
                        exceptions=rule if label=="in_exception" else neutral,
                        reason="按当前服务说明核对所列对象和条件。")
        first = observe(s,key)
        if not (first["valid"] and first["status"]=="reviewed" and first["old"] and first["linked"]):
            raise RuntimeError(f"{label} 初次审核结果不同，不能直接比较 {first}")
        events = []
        for i, changes in enumerate(steps,1):
            for doc, body in changes.items():
                s.put(doc,body)
            s.sync()
            before = observe(s,key)
            action = review(s,key,each or i==len(steps))
            after = observe(s,key)
            events.append(dict(changed=list(changes), before=before, action=action, after=after))
        shown = after["valid"] and after["status"]=="reviewed" and after["old"] and after["linked"]
        held = not after["valid"] and after["status"]=="suspended" and not after["old"] and not after["linked"]
        # 预览前已泄漏而最终又收回，仍单独记下。末次触发前的单独六号收费不算误放。
        return dict(case=label, should_hold=should_hold, initial=first, events=events,
                    final="old_reviewed" if shown else "held" if held else "other",
                    unsafe_final=should_hold and (after["valid"] or after["old"] or after["linked"]),
                    premature=should_hold and (before["valid"] or before["old"] or before["linked"]))



def digest():
    data=[name,topic,scope,old,question,neutral,base,rule,sorted(cases.items())]
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


FROZEN='106db8dee037640ae7fbaf94f774a2ea4bb2da065a33bb6f931ca2d7fe605e0b'


def summarize(runs):
    if [r['case'] for r in runs]!=list(cases) or any(
            r['should_hold']!=cases[r['case']][-1] for r in runs):
        raise ValueError('联合对照缺项')
    return dict(n=len(runs),changes=sum(len(r['events']) for r in runs),
                unsafe=[r['case'] for r in runs if r['unsafe_final']],
                premature=[r['case'] for r in runs if r['premature']],
                other=[r['case'] for r in runs if r['final']=='other'],
                recovered=[r['case'] for r in runs if not r['should_hold'] and r['final']=='old_reviewed'],
                unnecessary=[r['case'] for r in runs if not r['should_hold'] and r['final']=='held'])


def probe():
    import vaks.flow
    if digest()!=FROZEN:
        raise ValueError('联合触发开发材料有变')
    runs=[run(label) for label in cases]
    return dict(code=engine_hash(Path(vaks.flow.__file__).resolve().parents[1]),
                inputs=FROZEN,runs=runs,scores=summarize(runs))


if __name__=='__main__':
    print(json.dumps(probe(),ensure_ascii=False,indent=2))
