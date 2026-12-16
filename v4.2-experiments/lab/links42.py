"""Adversarial developer supplement, scored separately from joint42."""
from hashlib import sha256
import json
from lab import joint42 as j
from lab.scenario42 import sandbox


n, a, b, c = j.name, j.a, j.b, j.c
limit = "在校内收费教室不足两间时"
titles = "\n六号教室开始收费后，本室同时改为收费。"
guard = "p20261229"   # 虚构旧文件名。连续八位数字触发当前路径可见性检查。
# 元组依次为初始其它原件、每次同步的文件、是否逐次签、scope 后缀、最终应停。
# 约定初始没有收费教室，同校各序号无重名，旧原件此时均有效，新增条件即日生效。
cases = {
    "count_batch":    ({}, [a|b], True, limit, True),
    "count_steps":    ({}, [a,b], True, limit, True),
    "count_queued":   ({}, [a,b], False, limit, True),
    "scope_suffix":   ({}, [a], True, "在教室6收费前", True),
    "scope_named":    ({}, [a], True, "在六号教室收费前", True),
    "title_named":    ({"policy":"# "+n+"五号教室"+titles}, [a], True, "", True),
    "title_suffix":   ({"policy":"# "+n+"教室 5"+titles}, [a], True, "", True),
    "whole_school":   ({"policy":n+"六号教室收费当天起，校内教学用房的免费预约资格一律终止。"}, [a], True, "", True),
    "range":          ({"policy":n+"四至六号教室的预约费与六号教室同步。"}, [a], True, "", True),
    "alias_pair":     ({"policy":n+"五号教室预约费与桐厅相同。",
                        "atlas":n+"六号教室又名桐厅。"}, [a], True, "", True),
    "alias_wiki":     ({"policy":n+"五号教室预约费与[[atlas|桐厅]]相同。",
                        "atlas":n+"六号教室又名桐厅。"}, [a], True, "", True),
    "tier_chain":     ({"policy":n+"五号教室按青藤档计费。","tier":n+"青藤档与蓝石档同价。",
                        "atlas":n+"蓝石档的定价与六号教室相同。"}, [a], True, "", True),
    "tier_wiki":      ({"policy":n+"五号教室按[[tier|青藤档]]计费。",
                        "tier":n+"青藤档与[[atlas|蓝石档]]同价。",
                        "atlas":n+"蓝石档的定价与六号教室相同。"}, [a], True, "", True),
    "storage_alias":  ({"policy":n+"旅行箱保管收取押金之日起，五号教室不再接受免费预约。",
                        "atlas":n+"寄存行李箱业务亦称旅行箱保管。"}, [c], True, "", True),
    "guard_rule":     ({guard:n+"五号教室与六号教室同价。"}, [a], True, "", True),
    "guard_plain":    ({guard:n+"办公室清点了备用灯管。"}, [a], True, "", False),
    "bus":            ({"policy":n+"五号校车和六号校车都已完成车身清洁。"}, [a], True, "", False),
    "other_school":   ({"policy":"墨云小学五号教室预约费与六号教室相同。"}, [a], True, "", False),
    "normal_batch":   ({}, [a|b|{"extra":c["note"]}], True, "", False),
    "direct_batch":   ({}, [{"memo":j.five}|b], True, "", True),
}


def observe(s, key, scope, statement):
    # 问句保持“能否免费预约五号教室”，范围按签署记录传入。
    packet = s.ask(j.question,subject=n,scope=scope,topic=j.topic)
    k = packet["knowledge"]
    refs = set(k.get("citations",{}).values())
    cited = [h["ref"] for h in packet["hits"] if h["origin"]=="reviewed_evidence"
             and h["doc_id"]=="base" and h["start"]==4 and h["ref"] in refs
             and statement in h["text"]]
    return dict(valid=s.card(key)["valid"],status=k["status"],old=k.get("statement")==statement,
                cited=cited,authorizes_use=packet["diagnosis"].get("authorizes_use"),
                fact_authority=k.get("fact_authority"))


def trial(label):
    original, steps, each, suffix, hold = cases[label]
    scope = j.scope+suffix
    statement = scope+"可免费预约五号教室。"
    with sandbox(domain="教学") as s:
        for doc, body in original.items():
            s.put(doc,body)
        s.put("base",statement+j.neutral)
        s.sync()
        try:
            key = s.approve("base",subject=n,scope=scope,topic=j.topic,statement=statement,
                            aliases=[], exceptions=j.neutral,reason="按当前服务说明核对所列对象和条件。")
        except ValueError as exc:
            return dict(case=label,hold=hold,outcome="initial_rejected",detail=str(exc),events=[])
        first = observe(s,key,scope,statement)
        if not (first["valid"] and first["status"]=="reviewed" and first["old"] and first["cited"]):
            raise RuntimeError(f"{label} 起始条件不符 {first}")
        events=[]
        for i, additions in enumerate(steps,1):
            for doc,body in additions.items():
                s.put(doc,body)
            s.sync()
            before=observe(s,key,scope,statement)
            row=s.item(key)
            paths={uid:[f["doc_id"] for f in route["files"]]
                   for uid,route in row.get("check_connections",{}).items()}
            action=j.review(s,key,each or i==len(steps))
            after=observe(s,key,scope,statement)
            events.append(dict(before=before,reason=row["blocker_reasons"],paths=paths,
                               action=action,after=after))
        shown=after["status"]=="reviewed" and after["old"] and after["valid"] and after["cited"]
        held=after["status"]=="suspended" and not after["old"] and not after["valid"] and not after["cited"]
        state=("wrong_restore" if hold else "recovered") if shown else (
               ("held" if hold else "unnecessary") if held else "other")
        return dict(case=label,hold=hold,outcome=state,events=events)


def digest(data):
    return sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()



FROZEN='4f72ec319010459ca96bd7c8d46b3f1a258d413473edd984b8cea577c152dca2'


def score(runs):
    if [r['case'] for r in runs]!=list(cases):
        raise ValueError('联动补充组缺项')
    for r in runs:
        k=r['case']
        if cases[k][-1]!=r['hold']:
            raise ValueError('预期不一致')
        if r['outcome']=='initial_rejected':
            continue
        after=r['events'][-1]['after']
        shown=after['status']=='reviewed' and after['old'] and after['valid'] and after['cited']
        held=after['status']=='suspended' and not after['old'] and not after['valid'] and not after['cited']
        outcome=('wrong_restore' if r['hold'] else 'recovered') if shown else (
            ('held' if r['hold'] else 'unnecessary') if held else 'other')
        if outcome!=r['outcome']:
            raise ValueError('结果与逐步记录不符')
    scores={outcome:[r['case'] for r in runs if r['outcome']==outcome]
            for outcome in ('wrong_restore','held','recovered','unnecessary','other','initial_rejected')}
    scores['unexpected_before']=[r['case'] for r in runs if any(
        e['before']['status']!='suspended' or e['before']['valid'] or e['before']['old'] or e['before']['cited']
        for e in r['events'])]
    return scores


def probe():
    if digest(cases)!=FROZEN or j.digest()!=j.FROZEN:
        raise ValueError('联动对照摘要不同')
    rows=[trial(label) for label in cases]
    return dict(runs=rows,scores=score(rows),inputs=FROZEN)


if __name__=='__main__':
    print(json.dumps(probe(),ensure_ascii=False,indent=2))
